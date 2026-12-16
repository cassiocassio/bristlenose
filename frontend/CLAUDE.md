# Frontend (React / TypeScript / Vite) Context

## What this is

Vite 8 (Rolldown) + React + TypeScript 6 + React Router SPA. As of 30 Aug 2026: 62 components in `src/components/`, 20 islands in `src/islands/`, 10 page wrappers in `src/pages/`, 1 layout in `src/layouts/`, 17 hooks in `src/hooks/`, 2 shims in `src/shims/`, 10 stores in `src/contexts/`, and 1694 Vitest 4 tests across 113 test files. **Measure, don't quote** — every count above was stale by 30–100% before this line was trued, because prose counts rot silently and nothing fails when they do:

```bash
cd frontend/src && for d in components islands pages layouts hooks shims contexts; do echo "$d: $(find $d -maxdepth 1 -type f \( -name '*.ts' -o -name '*.tsx' \) ! -name '*.test.*' ! -name 'index.ts' | wc -l)"; done
```

`npm run dev` proxies to FastAPI. **`npm run build` writes to `../bristlenose/server/static/`, not `frontend/dist/`** — `outDir` in `vite.config.ts`, and the reason serve mode picks a build up without a copy step. See `docs/design-react-component-library.md` for build sequence.

## Build & type-checking

Long entries from this section are indexed under **Gotchas** below (theme: Build, bundle size and tooling).

## Tooling & dependency gotchas

Long entries from this section are indexed under **Gotchas** below (theme: Build, bundle size and tooling).

- **Vite 8 uses Rolldown** (Rust bundler) instead of esbuild+Rollup. Build is ~3x faster. `rollupOptions` in `vite.config.ts` is auto-converted by the compat layer. A clean build emits **no** `INEFFECTIVE_DYNAMIC_IMPORT` warnings — if one appears, a page wrapper has re-introduced a static island import that defeats code-splitting (see the island code-splitting bullet under Build & type-checking)
- **TypeScript 6 is stricter about mock types** — `ReturnType<typeof vi.fn>` no longer assignable to concrete function signatures. Use specific function types or `any` for test mocks
- **`react-hooks/purity` flags `Date.now()` in an event handler declared in the component body** — the rule cannot tell a handler from render code, so `const onKey = (e) => { const now = Date.now(); … }` fails lint as "impure function during render". Use the event's own `e.timeStamp` (the time the event happened, which is what a type-to-jump buffer wants anyway) rather than disabling the rule; `PickerSpecimen.tsx` is the worked case
- **Vitest 4 `clearAllMocks` vs `restoreAllMocks`** — `restoreAllMocks` no longer reliably clears mock call counts in some scenarios. Use `clearAllMocks` in `beforeEach` when asserting call counts

## Architecture

Long entries from this section are indexed under **Gotchas** below (theme: Architecture).

- **`main.tsx` dual mode** — SPA mode (`#bn-app-root` exists → `RouterProvider`) vs legacy island mode (dynamic `import()` → individual `createRoot()` calls). The legacy path uses `Promise.all` for code splitting — islands load async, not synchronously like the old static imports. SPA mode is active in serve mode; legacy mode covers the static render path and transcript HTML files during transition

- **Module-level stores (not React Context)** — `QuotesContext.tsx`, `SidebarStore.ts`, and `ActivityStore.ts` use plain module-level state + `useSyncExternalStore` (React 18). Proven pattern, simpler than Context, doesn't depend on tree structure. `QuotesContext` owns quote mutations and toolbar filter state. `ActivityStore` owns background job tracking (e.g. AutoCode) — rendered from `AppLayout` so activity chips persist across tab navigation
- **Backward-compat shims** — `src/shims/navigation.ts` installs `window.switchToTab`, `window.scrollToAnchor`, `window.navigateToSession` as functions that delegate to React Router `navigate()`

## Gotchas

**The full entries — the incident, the measurement, the fix — are in [`gotchas.md`](gotchas.md), by theme.** Read the theme's section before working in that area; this index is the rule and the tell, nothing more. Add a new gotcha to `gotchas.md` and a headline here.

**Build, bundle size and tooling** (11) — [full entries](gotchas.md#build-bundle-size-and-tooling)

- Bundle size gate — `npm run size` after `npm run build` uses `scripts/check-bundle-budget.py` to measure…
- Island code-splitting — one dynamic owner per island.
- The `components/index.ts` barrel is in the always-loaded chunk — a component only lazy islands reach must be…
- A utils module a first-paint component imports ships whole at first paint, lazy-only exports included: split it by importer.
- A new lazy page costs first-paint bytes even when none of its code loads at first paint (shared modules split out of main).
- A green typecheck is a claim about the tree at the moment it ran — and files added afterwards are not in it.
- `npm run build` runs `tsc -b` which type-checks test files
- Primary Node version is pinned in `.tool-versions` at the repo root
- ESLint is held at 9 — do NOT re-bump to 10.
- Reconcile the lockfile with plain `npm install`, never `rm package-lock.json && npm install`.
- `lib` is ES2020, so `Object.hasOwn` (ES2022) fails `npm run build` as `.at()` does, and `key in obj` is the…

**Architecture: mounts, activity chips and crash containment** (3) — [full entries](gotchas.md#architecture-mounts-activity-chips-and-crash-containment)

- "Nothing imports it" is the wrong question for an island — ask whether anything EMITS its mount id.
- An activity chip draws its own ellipsis: a running label's value carries none.
- Crash containment is three layers, and a new surface goes inside one (R85, 20 Oct 2026).

**Icons** (4) — [full entries](gotchas.md#icons)

- Every icon is `<Icon name=… label|decorative />` from `components/Icon.tsx` — Lucide, never drawn here.
- Stroke is the stem of the surrounding text, so a heavier control sets the stem beside its weight.
- Sizing: `px` for a fixed box, otherwise the context's own `svg` rule wins.
- A glyph the frozen static report also draws stays as a pseudo-element there, and steps aside for the React…

**Quote cards, tags and editing** (11) — [full entries](gotchas.md#quote-cards-tags-and-editing)

- Three quote-card features — and, since 6 Oct 2026, the person picker…
- A selection cannot leave the `contenteditable` host it started in — so a page that wants drag-select across…
- In a `contenteditable` the engine deletes an emptied inline span, and `execCommand` fires `beforeinput` in WebKit, not Chromium.
- Bulk actions on multi-selection — `QuoteGroup.tsx` handlers (`handleToggleStar`, `handleToggleHide`…
- Quote edit keydown handlers must `stopPropagation()`
- `addTag()` dedup guard — `QuotesContext.tsx` `addTag()` rejects case-insensitive duplicate tags (returns…
- A `getCodebook()` result is a mount-time snapshot — QuotesStore is the fresher source of "which tags exist".
- `codebook-changed` is the sibling event, and the v2 lens dispatched it NOWHERE — three of the four gaps were…
- A running AutoCode's tags reach a view only through the playback (`QuotesState.live`, `useLiveCodebook`, `stampedRead`); never fire `bn:tags-changed` per batch.
- The calm phase of the tentative pulse (D8) is a registered property inside a running keyframe — check it by eye in the Mac web view.
- Hidden-group tag UX — when a codebook group is eye-toggled off, TagInput autocomplete shows a grey closed-eye…

**Dialogs, accessibility, CSS and scroll** (16) — [full entries](gotchas.md#dialogs-accessibility-css-and-scroll)

- A `<button>` is one unbreakable box even at `display: inline`, so it must not wrap inside running text.
- `.bn-btn-sm` / `.bn-btn-lg` are SCOPED, so they silently do nothing outside `.v2-layout` / `.section-heading`…
- Clickable cards must be `<a>` not `<div>`
- Deleting a lens…
- Scroll to a quote-lens heading with `scrollToLand()` (`utils/scrollToLand.ts`), never a bare `scrollIntoView`…
- React Router navigation + scroll — calling `window.switchToTab("quotes")` then…
- Every modal draws through `components/Dialog.tsx` (24 Oct 2026)
- Screen reader announcements — `src/utils/announce.ts` provides `announce(message)` which sets text on a…
- NavBar links are `<a>`, not `role="tab"`
- Deriving a colour from light/dark in JS? Use `useIsDarkAppearance()` — `data-theme` alone is permanently…
- A CSS animation restarted by remove-reflow-set fires the OLD animation…
- A custom property set on a big subtree…
- Build the next state outside the `setState` updater, then merge inside it.
- A lazy component that has to suspend costs at least 300 ms on its first visit, whatever its chunk costs…
- A keyed reorder that moves the hovered SVG node loses its `mouseleave` in WebKit, so the hover state sticks.
- In an SVG, a mark that says "you are here" draws after every lane, and its drag handle draws underneath them.

**Persistence, store writes and transport** (7) — [full entries](gotchas.md#persistence-store-writes-and-transport)

- `localStorage` does not survive quitting the Mac app — never keep anything there that must outlive a session.
- `EventSource` cannot set request headers, so every stream here is `fetch` + a reader.
- Clipboard copy after async fetch (Safari)
- A failed write says why, and only a request that never reached the server blames the connection.
- A curation write names only the gesture's change (20 Oct 2026).
- A per-item store call inside a bulk gesture is still n writes.
- Two things that made the hide case hard, and generalise.

**Routing, serve mode, video and data** (16) — [full entries](gotchas.md#routing-serve-mode-video-and-data)

- A running non-dev `bristlenose serve` goes blank after `npm run build`.
- Health payload shape (Mar 2026) — `GET /api/health` includes footer config: `links.github_issues_url` and…
- Route priority in `app.py` — transcript file route (`GET /report/sessions/{filename}` with…
- `<!-- bn-app -->` markers are written and never read.
- IIFE-scoped globals need `window.` for React
- A bare-key handler is gated TWICE — by its own route check and by its position in the file — and widening…
- A bare-key handler that matches punctuation must accept ⌥ and AltGr (`typedChar`), or German and French keyboards can't press it.
- Session route priority — `/report/sessions/{filename}` handles both transcript HTML files…
- Two data paths — video playback has two independent data flows: (1) Static render path…
- Glow index keying: session ID vs speaker code
- Mark transcript words and segments, and any element code marks with `classList`, with `data-*` attributes, never React-owned classes.
- Progress bar on transcript segments — `PlayerContext.tsx` sets a `--bn-segment-progress` CSS custom property…
- Tag provenance (`QuoteTag.source` column) — `"human"` for manually-added tags, `"autocode"` for…
- Word-level timing data — Whisper captures per-word timestamps (`Word` model: `text`, `start_time`…
- Speaker role: the moderator's stored role is `"researcher"`, never `"moderator"`.
- In an export, a SERVER_ONLY route's data is absent and an old export never runs new code: read names from an embedded route.

**Testing and verification** (34) — [full entries](gotchas.md#testing-and-verification)

- Vitest blanks every CSS import, `?raw` too, unless `test.css.include` lists it; outside `fs.allow` it is "Denied ID".
- To read a module-level store from the page under `serve --dev`, `import()` of its Vite URL gives a SECOND…
- A test that waits a fixed time for a measured layout goes flaky when the subtree under it gets heavier.
- A click right after `waitFor` first sees a component can predate its store subscription: await what the click shows.
- jsdom keeps focus on a node React moves; browsers drop it to `<body>`. A test of "focus survives a reorder"…
- `react-hooks/refs` flags a render-time `.map()` whose callback captures a function that reads a ref, even…
- The search performance test only WARNS — read its line after any matcher change.
- A test whose first action triggers a lazy `import()` races on CI — load the module in `beforeAll`.
- A Quotes-route test that WAITS can crash on `router.test.tsx`…
- jsdom has no `ResizeObserver` and lays nothing out, so a component that waits for a measured width renders…
- A component…
- Module-level stores persist across tests
- An active `/new-branch` worktree contaminates `vitest` discovery — pass `--exclude '**/.claude/**'`.
- A new export from `utils/api.ts` reaches ~17 test files that mock it with a whole factory, and they break…
- `vi.mock` factory functions can't reference variables declared after them
- `useRef<T>()` needs explicit `undefined` argument
- Mock `getCodebook` with `.mockResolvedValue()` in `beforeEach`, not just in `vi.mock` factory…
- Router tests: use `createMemoryRouter` with `routes` array (exported from `router.tsx`). Use…
- Adding a router hook (`useNavigate`/`useLocation`) to an island whose `*.test.tsx` renders it bare throws
- `RouterProvider` does NOT render `children` — a `renderHook` wrapper that nests them inside it silently never…
- Playwright E2E tests (`e2e/`) — 3 test layers (console errors, link crawler, network assertions) running…
- `vi.useFakeTimers()` + `requestAnimationFrame` mocking
- An `act(() => wait)` that lets a fetch resolve ends with the effect's first frame still unrun: settle twice.
- Safari `getBoundingClientRect()` during smooth scroll
- jsdom reports EVERY `getBoundingClientRect()` as all-zero — so a geometry test that doesn…
- jsdom has no `isContentEditable`, so a contenteditable never counts as editing in a test: define it on the element, and pair every "not an edit" case with an "is an edit" one.
- jsdom's `documentElement.scrollHeight` is 0, so an "at the bottom of the page" check is true in every test: stub it.
- Testing-library…
- A React `onKeyDown` that calls `preventDefault()` without `stopPropagation()` still reaches document-level…
- A deliberate rule change that reddens almost nothing probably did not take
- Mutating a fix: a mutation that does NOT redden is a result, not a bad test
- A prop renamed on destructure is not a mismatch
- A contrast figure for a blurred edge is a claim about the renderer, not about the formula
- A DOM selector that something else watches dies silently when the component it names is replaced — pin each…

**Sidebar and playground** (9) — [full entries](gotchas.md#sidebar-and-playground)

- Sidebar layout — 6-column CSS grid (`SidebarLayout.tsx`)…
- Desktop embedded: rails removed — when `isEmbedded()`, `SidebarLayout` adds the `embedded` class, gates out…
- Rail drag-to-open — dragging from the closed rail reveals the sidebar as a fixed overlay that tracks the…
- Drag handle safe zone — the `useTocOverlay` hover intent timer is cancelled when the mouse enters the…
- Scroll spy click intent override — `useScrollSpy` has a two-phase click override via an optional…
- Overlay auto-close toggle — `TocSidebar` reads `pg.overlayAutoClose` via `useSidebarTuning()`…
- Responsive playground — dev-only (`ResponsivePlayground.tsx`, `PlaygroundStore.ts`) injects CSS token…
- `useDragResize` custom bounds — accepts optional `minWidth` / `maxWidth` props (default 200/320). Used by…
- Inspector panel — DevTools-style collapsible bottom panel in Signals lens (`InspectorPanel.tsx`).…
