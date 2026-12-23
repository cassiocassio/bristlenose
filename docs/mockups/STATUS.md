# Mockup status register

Every mockup, its last edit, and its lifecycle. States and their meaning are
defined in [README.md](README.md#lifecycle).

**A file whose last entry is `IMPLEMENTED` is the current truth** — that is the one
to point at. `SUPERSEDED` and `ABANDONED` entries say *why* in a clause; that clause
is what stops the same idea being proposed again.

**All 241 register rows are classified** as of 30 Oct 2026 — 112 IMPLEMENTED ·
36 SANDPIT · 21 SUPERSEDED · 27 PROPOSED · 7 PARKED · 1 ABANDONED ·
37 *unreviewed*. A new mockup
should be added here when it lands, or it becomes the next backlog. Recount rather
than adjust — a tally in prose is a tally nothing recomputes:

```bash
cd /Users/cassio/Code/bristlenose && .venv/bin/python scripts/check-mockup-register.py
```

The corpus is **tracked mockups plus any gitignored one present on disk** — nine
carry verbatim participant speech and so cannot be committed to a public repo, but
they have a lifecycle worth recording and the gate requires a row for each. A file
that is untracked and not ignored is work in flight and is deliberately exempt.
The other side of that exemption: a row for a file you have not yet `git add`ed fails
as "names a file that does not exist", so stage the new mockup before running the
gate (found 4 Dec 2026).
Note the gate can only check that second class on a machine that holds them: CI
never checks out an ignored file.

Dates come from `git log` **for the tracked majority**; regenerate rather than
hand-edit those. The nine gitignored mockups have no git history to read, so their
dates are necessarily hand-written — the instruction and the corpus disagree for
exactly those rows. Where a timeline carries no date the evidence gave none — the
state is still evidenced, the day is not.

## study safety

| File | Last edit | Lifecycle |
| --- | --- | --- |
| `about-window-directions.html` | 5 Dec 2026 | *unreviewed* — added by `bfb08af5c`; registered 15 Dec 2026 so the gate holds, not yet classified against the code |
| `beta-copy-after-the-choice.html` | 12 Dec 2026 | PROPOSED 12 Dec 2026 · approved by the owner · built on `main` 15 Dec 2026 as Work on a Copy (`docs/design-schema-evolution.md` plan step 6), not yet released — what follows each answer |
| `beta-copy-before-upgrade.html` | 12 Dec 2026 | PROPOSED 12 Dec 2026 · approved by the owner · built on `main` 15 Dec 2026 as Work on a Copy (`docs/design-schema-evolution.md` plan step 6), not yet released — the offer of a copy before a beta updates a study |
| `beta-copy-flow-logic.html` | 14 Dec 2026 | PROPOSED 13 Dec 2026 · approved by the owner · built on `main` 15 Dec 2026 as Work on a Copy (`docs/design-schema-evolution.md` plan step 6), not yet released — the states, events and sequence behind the screens |
| `beta-copy-needs-updating.html` | 15 Dec 2026 | PROPOSED 15 Dec 2026 · approved by the owner · built on `main` 15 Dec 2026 as Work on a Copy (`docs/design-schema-evolution.md` plan step 6), not yet released — Cancel goes back where you were; the row reads “needs updating” |
| `beta-copy-walk-questions.html` | 15 Dec 2026 | PROPOSED 14 Dec 2026 · approved by the owner · built on `main` 15 Dec 2026 as Work on a Copy (`docs/design-schema-evolution.md` plan step 6), not yet released — the owner's walk questions and their answers |
| `mcp-lab.html` | 14 Nov 2026 | SANDPIT — an instrument, not a design: researcher prompts run against the MCP tools on a synthetic study, with the real output beside each prompt and a comment box. Regenerate with `experiments/mcp-lab/run_lab.py`; tool calls are chosen by hand, not by a live model. |
| `multi-mac-draft-recovery.html` | 28 Oct 2026 | PROPOSED — recovery disclosure and copy separation within the existing status popover; the illustrated reader is not implemented or approved to ship. |
| `multi-mac-study.html` | 27 Oct 2026 | PARKED — historical full N-Mac/version-choice exploration; not the sequential v1 build target and not shipped. |
| `multi-mac-v1-guards.html` | 27 Oct 2026 | PROPOSED — reduced enforced-lock review aid; warning-only comparisons are historical and do not authorise release. The optional reader remains deferred and unshipped. |
| `newer-study-refusal.html` | 12 Dec 2026 | PROPOSED 12 Dec 2026 · approved by the owner · built on `main` 15 Dec 2026 as Work on a Copy (`docs/design-schema-evolution.md` plan step 6), not yet released — the refusal of a study written by a newer build |
| `paywall-iap-fixes.html` | 25 Nov 2026 | PROPOSED 25 Nov 2026 · IMPLEMENTED 25 Nov 2026 — owner approved all four; price leads, plan name shown, trial length from StoreKit worded by the `trialDays` plural, Ask to Buy says to press Analyse again. Since 27 Nov the sheet is 540 pt, not the mockup's 460, and a footnote link row too wide for it stacks (`b9d015bd0`) |
| `screens-board-layout-alternatives.html` | 5 Dec 2026 | *unreviewed* — added by `c443f3fe6`; registered 15 Dec 2026 so the gate holds, not yet classified against the code |
| `screens-shot-zoom-grid.html` | 5 Dec 2026 | *unreviewed* — added by `e37b973bb`; registered 15 Dec 2026 so the gate holds, not yet classified against the code |
| `sessions-removed-or-missing-mac-row.html` | 11 Dec 2026 | *unreviewed* — added by `37537303c`; registered 15 Dec 2026 so the gate holds, not yet classified against the code |
| `sidebar-finder-tags.html` | 5 Dec 2026 | *unreviewed* — added by `0e097ebeb`; registered 15 Dec 2026 so the gate holds, not yet classified against the code |
| `study-startup-refusal.html` | 28 Oct 2026 | PROPOSED — reuses native failure row/popover/unavailable patterns for reduced startup refusal; source review clean after accurate heading/details-toggle fixes. Visual inspection blocked by browser policy; owner approval pending. No production UX wiring. |

## analysis

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `analysis-failure-states.html` | 3 Sep 2026 | IMPLEMENTED — the *surface* ships (`ProjectDiagnosticPopover.swift`); cited as the mockup (“16 states, real SF Symbols”) by `design-pipeline-diagnostic-popover.md`. Its proposed three-part body (state · cause · action) and shortfall count do **not** ship — verified 6 Oct 2026, the popover still renders `degradedBody`/`bucketsBody` only; they are phases C/E of `design-project-condition.md`, so point at that doc for what is built |
| `analysis-inspector-panel-v2.html` | 19 Mar 2026 | PROPOSED 19 Mar 2026 · SUPERSEDED 19 Mar 2026 by `analysis-inspector-panel-v3.html` — second iteration |
| `analysis-inspector-panel-v3.html` | 19 Mar 2026 | PROPOSED 19 Mar 2026 · IMPLEMENTED — `InspectorPanel.tsx` ships |
| `analysis-inspector-panel.html` | 19 Mar 2026 | PROPOSED 19 Mar 2026 · SUPERSEDED 19 Mar 2026 by `analysis-inspector-panel-v2.html` — first iteration |
| `analysis-lifecycle-states.html` | 22 Oct 2026 | IMPLEMENTED — the analysis lifecycle states ship on the sidebar row, except “inCloud — downloading”, never built and removed 22 Oct 2026 (`docs/design-cloud-files.md`) |

## chat-lens

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `agent-panel.html` | 3 Dec 2026 | PROPOSED 3 Dec 2026 (rev 2) — the in-app research agent's native inspector: word-accurate frames for O2; F1 found by meaning with the proposed set chip (A17); B1 landing in the report, with the click; U1 hide with preview; a chat-answered question and X1; the model pop-up M1/M3 and the short statuses; S1 (spike only); a 300 pt check in en/de/fr/pl/ru; a running turn; the blind unhide; chat history; the squeeze at 1440 pt. Owner waived the UX gate for the experimental spike branch only (3 Dec 2026); review for main still pending. |
| `chat-lens-ask-in-quotes.html` | 30 Jul 2026 | IMPLEMENTED — the cited question box ships |
| `chat-lens-sidebar-lens.html` | 30 Jul 2026 | IMPLEMENTED — the chat lens ships (`server/chat_lens.py`) |

## cloud-fetch

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `cloud-fetch-states.html` | 22 Oct 2026 | PROPOSED 1 Aug 2026 · **ABANDONED 22 Oct 2026** — rejected for everything cloud-related: the fetch states (`cloudFetching`, `cloudFetchSlow`, `cloudFetchFailed`) were never built, and the `inCloud` state and cloud glyph it draws were deleted (`bbf75243`). It is not the visual spec for anything cloud. Policy: `docs/design-cloud-files.md`; the label's history: `docs/design-cloud-wait-label.md`. The sidecar's bounded read (`ensure_materialised`) is built, but as an ordinary per-file failure, not as anything drawn here. Do not pick them up. _(Was: IMPLEMENTED — “Every state, message and copy rule … open it, it’s the visual spec”.)_ |

## cloud-import

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `cloud-import-consent-reality.html` | 17 Aug 2026 | IMPLEMENTED — the consent surface ships |
| `cloud-import-failure-states.html` | 17 Aug 2026 | IMPLEMENTED — cloud-import failure states ship |
| `cloud-import-recordings-grid.html` | 16 Aug 2026 | IMPLEMENTED — the recordings grid ships |
| `cloud-import-recordings-only-toggle.html` | 17 Aug 2026 | IMPLEMENTED — the recordings-only toggle ships |
| `cloud-import-scope-choice.html` | 17 Aug 2026 | IMPLEMENTED — the scope choice ships |
| `cloud-import-sidebar-progress.html` | 17 Aug 2026 | IMPLEMENTED — `ProjectSubtitle.importingBatch` renders “3 of 4” per this |
| `cloud-import-states.html` | 15 Aug 2026 | IMPLEMENTED — cloud import ships (16 Swift files); MS + Google tenants live |
| `cloud-import-three-platforms.html` | 16 Aug 2026 | IMPLEMENTED — Teams / Google / Zoom surfaces ship |
| `cloud-import-transcript-pairs.html` | 1 Oct 2026 | *unreviewed* — landed with `1446e4d` (the transcripts plan, §5e names it as the grid mockup); not yet classified against the code |

## codebook

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `manual-tag-management.html` | 4 Dec 2026 | PROPOSED 4 Dec 2026 — the Manual tags page, playable: select several tags (⌘-click, ⇧-click in reading order across groups, Select All), drag the selection to a group, New group or a tag (merge), Merge Codes… with a keep picker, delete, and Edit ▸ Undo for each; a switch plays delete confirmations kept or dropped; plan `docs/design-manual-tag-management.md`; generator `manual-tag-management.gen.py` |
| `codes-menu-focus.html` | 13 Sep 2026 | *unreviewed* — added by `a4c51086`; cited as the mockup by `docs/design-codebook-focus.md`, whose § on shipping says focus "can ship click-only, exactly as signal cards did". Whether it did has not been checked. |
| `codebook-applied-slot.html` | 24 Nov 2026 | PROPOSED 24 Nov 2026 · IMPLEMENTED 24 Nov 2026 (`CodebookV2Slot.tsx`; `docs/design-codebook-v2.md` D12 as-built) — one top-right slot on card and page (AutoCode button → AutoCoding… → Applied cartouche, words decided 24 Nov), alignment variants (B, on the title baseline, chosen 24 Nov), Uninstall beside Review (hidden mid-run), the button back to resume a stopped or failed run, the explainer line corrected, counts kept as shipped (24 Nov), the catalogue headed “Codebook Library” (24 Nov); builds on `codebook-catalogue-install-on-page.html` (6c) |
| `autocode-levels-slider.html` | 24 Nov 2026 | PROPOSED 24 Nov 2026 — the review dialog's threshold slider as a levels control, two candidates against today (437c27b24); lifecycle beyond that *unreviewed* |
| `autocode-mac-popup.html` | 23 Nov 2026 | PROPOSED 23 Nov 2026 — the Mac AutoCode pop-up, from the regression-audit rulings D29-D38 (97666319f); lifecycle beyond that *unreviewed* |
| `autocode-open-questions.html` | 23 Nov 2026 | PROPOSED 23 Nov 2026 — the mockup that closed six open questions of the AutoCode landing plan (d5610c44d); lifecycle beyond that *unreviewed* |
| `autocode-progress-states.html` | 23 Nov 2026 | PROPOSED 23 Nov 2026 — AutoCode's progress states, with the landing lab (279c0b0f2); lifecycle beyond that *unreviewed* |
| `autocode-review-dialog.html` | 23 Nov 2026 | PROPOSED 23 Nov 2026 — the phase 2 review dialog (97666319f), approved as D39 in `docs/design-autocode-landing-plan.md`; lifecycle beyond that *unreviewed* |
| `codebook-author-links.html` | 24 Nov 2026 | PROPOSED 24 Nov 2026 — every codebook's author card, current against proposed short link labels, at the real gutter (31646c294); lifecycle beyond that *unreviewed* |
| `tag-sidebar-autocode-histogram.html` | 23 Nov 2026 | PROPOSED 23 Nov 2026 — an AutoCode histogram at the top of the tag sidebar (24e947017); lifecycle beyond that *unreviewed* |
| `codebook-pending-count.html` | 24 Nov 2026 | PROPOSED 24 Nov 2026 · IMPLEMENTED 24 Nov 2026 (`9fae1204b`; D10 as-built) — the Codebook sidebar's pending count: the owner's rule (on, off, selected) to click through beside shipped, then thirteen styles on the shipped sidebar, with live contrast per palette and scheme; the shipped pill vanishes on the selected row; generator `codebook-pending-count.gen.py` |
| `codebook-audit.html` | 17 Feb 2026 | PROPOSED 17 Feb 2026 · IMPLEMENTED — the vanilla-JS→React migration audit; that migration is complete, so this is a historical record, not a plan |
| `codebook-disable-old-vs-new.html` | 26 Jul 2026 | IMPLEMENTED — the switch-off treatment ships |
| `codebook-header-library-button.html` | 21 Aug 2026 | IMPLEMENTED — the Browse Library button ships in the header |
| `codebook-catalogue-install-on-page.html` | 24 Oct 2026 | PROPOSED 24 Oct 2026 — an idea: catalogue cards lose Install/Uninstall (installed marker A/B/C instead), Install lives only on the codebook page with a line saying what it starts |
| `codebook-browse-card-author.html` | 24 Oct 2026 | IMPLEMENTED 24 Oct 2026 — option B: author at the sidebar/page weight, title at 700, Install/Uninstall back to the system button size |
| `codebook-library-states.html` | 1 Aug 2026 | IMPLEMENTED — enabled/disabled library states ship |
| `codebook-llm-state-matrix.html` | 3 Sep 2026 | PROPOSED 3 Sep 2026 — the codebook × LLM state audit and the decisions taken against it |
| `codebook-section-headers.html` | 19 Feb 2026 | SANDPIT — a section-header style audit |
| `codebook-v2-author.html` | 29 Aug 2026 | IMPLEMENTED — author attribution ships on codebook cards |
| `codebook-v2-autocode-button.html` | 31 Aug 2026 | PROPOSED 31 Aug 2026 · IMPLEMENTED 31 Aug 2026 — the Install → Uninstall → Review arc |
| `codebook-v2-autocode-progress.html` | 31 Aug 2026 | IMPLEMENTED — the AutoCode progress chip ships |
| `codebook-v2-external-links.html` | 30 Aug 2026 | IMPLEMENTED — external author links ship |
| `codebook-v2-messages.html` | 3 Sep 2026 | PROPOSED 30 Aug 2026 · IMPLEMENTED 30 Aug 2026 — drove `ae050e56`, `1d1eb3a0`, `96de7724`; its “what this needs” section is a diagnosis of a fixed problem |
| `codebook-v2-parity.html` | 29 Aug 2026 | IMPLEMENTED — the v1→v2 parity checklist; v2 is the lens |
| `codebook-v2-prototype.html` | 30 Aug 2026 | IMPLEMENTED — the v2 lens ships |
| `codebook-v2-rail.html` | 29 Aug 2026 | IMPLEMENTED — the navigator moved to the standard left sidebar |
| `codebook-v2.html` | 29 Aug 2026 | IMPLEMENTED — “**The mockup is the spec.**” The v2 lens ships |

## dashboard

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `dashboard-10-ideas.html` | 9 Jul 2026 | PROPOSED 9 Jul 2026 — salvaged from a **discarded** native-experiment branch (`03a260d3` postmortem); an idea catalogue, never a plan |
| `dashboard-assembled.html` | 25 Jul 2026 | SANDPIT — “the assembly at real viewport width, no stage: **resize the browser**”. An instrument for the parked signal-grid work, not a design in its own right |
| `dashboard-autolayout.html` | 14 Jul 2026 | PROPOSED 14 Jul 2026 · **PARKED** — “Vision (parked, **do NOT build now**)”; the dashboard responsive redesign is post-TestFlight |
| `dashboard-coverage-box.html` | 22 Feb 2026 | PROPOSED 22 Feb 2026 · IMPLEMENTED — coverage renders on the Dashboard |
| `dashboard-heatmap-encoding-collision.html` | 17 Jul 2026 | SANDPIT — the demonstration behind a ruling: “**full evidence in** `dashboard-heatmap-encoding-collision.html`”. It shows an encoding failing, so it stays useful whether or not the grid is ever built |
| `dashboard-phase1-review.html` | 16 Nov 2026 | *unreviewed* — added by `47b489ed8`; not yet classified against the code |
| `dashboard-signal-grid-sizing.html` | 19 Jul 2026 | SANDPIT — called a “**size sandbox**” by its own design doc; the sizing instrument behind the parked signal grid |
| `dashboard-signal-grid.html` | 17 Jul 2026 | PROPOSED 17 Jul 2026 · **PARKED** — “**the widget**” of the signal-grid design. Not shipped: no signal grid in `frontend/src`, none on the Dashboard, and its design doc records the effort as parked alongside `dashboard-autolayout.html` |
| `dashboard-theme-list-stress-test.html` | 17 Jul 2026 | SANDPIT — a stress test, not a design |
| `dashboard-widget-gallery.html` | 25 Jul 2026 | PROPOSED 25 Jul 2026 · **PARKED** — the widget half of the parked dashboard vision |

## edo

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `discussion-all-sessions.html` | 18 Oct 2026 | IMPLEMENTED 18 Oct 2026 — the all-sessions default, per-session measure/grid, quote-count thirds and drill-in ship in `DiscussionLens.tsx`; `design-discussion-lens-plan.md` names this mockup and commit `538a2869`, with review fixes through `1e173fc42`. |
| `discussion-guide-tabs.html` | 4 Oct 2026 | IMPLEMENTED 4 Oct 2026 — the Discussion lens's guide tabs with and without a guide: “Normalised questions” and “Your guide” / “Add your guide”, the upload block, Summary or the guide's file name as a link that chooses another, the key at the top showing only the marks in view, a faint mid dot when no guide is uploaded. Built in `islands/discussion/DiscussionLens.tsx` |
| `discussion-lens-layout.html` | 4 Oct 2026 | IMPLEMENTED 4 Oct 2026 — what gives way as the window narrows: the projects column first, then the guide narrows to 200 px, then folds when the conversation would drop under its 368 px floor; the toolbar's Discussion Guide button. Built as `islands/discussion/guidePanel.ts` with the shared `fitPanels` rule |
| `discussion-quote-parity.html` | 19 Oct 2026 | PROPOSED 19 Oct 2026 · IMPLEMENTED 19 Oct 2026 — Discussion now uses the report's own `QuoteCard`; the decided parity behaviour ships in `7940adc77`. |
| `discussion-selected-column.html` | 18 Oct 2026 | SANDPIT 18 Oct 2026 · IMPLEMENTED 18 Oct 2026 (variant D) — the chosen pale sliding accent wash behind the selected session's cells ships in `discussion.css` and `DiscussionLens.tsx` (`946b0c47d`). |
| `edo-colour-palette.html` | 2 Jul 2026 | IMPLEMENTED — `theme/colors/palette-edo.css` ships |
| `edo-theme-studio.html` | 2 Jul 2026 | SANDPIT — the Edo palette tuner; `colors/palette-edo.css` ships |
| `edo-website-palettes.html` | 26 Sep 2026 | *unreviewed* |
| `edo2-lab.html` | 15 Nov 2026 | *unreviewed* — added by `b00bb664c`; not yet classified against the code |

## export

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `export-menu-comparison.html` | 22 Jun 2026 | PROPOSED 22 Jun 2026 · IMPLEMENTED — export reached macOS parity; the “parked” note inside refers to Miro push and PowerPoint slides, not to this mockup |
| `export-popover-lenses.html` | 22 Jun 2026 | PROPOSED 22 Jun 2026 · IMPLEMENTED — the per-lens export surface ships |

## mcp

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `fit-cascade-lab.html` | 15 Oct 2026 | *unreviewed* — added by `ed116819`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `mcp-agents-pane.html` | 22 Aug 2026 | IMPLEMENTED — “the pane design is … drawn at the shipped” size; `MCPAgentsSettingsView.swift` ships |
| `mcp-extension-ux.html` | 3 Aug 2026 | IMPLEMENTED — the `.mcpb` extension shipped 1 Aug 2026 |
| `mcp-spike-ux-walkthrough.html` | 22 Oct 2026 | PROPOSED 1 Aug 2026 · IMPLEMENTED — the spike accepted 30 Jul 2026; its “In iCloud” row and `icloud` glyph are history (removed 22 Oct 2026, `docs/design-cloud-files.md`) |
| `mcp-files-and-folders.html` | 29 Sep 2026 | *unreviewed* — landed with `8f29792`; `docs/design-mcp-files-and-folders.md` describes it as the fallback route's copy; not yet classified against the code |
| `mcp-native-proxy-decisions.html` | 29 Sep 2026 | *unreviewed* — landed with `c6a653b` alongside `docs/design-mcp-native-proxy.md`; not yet classified against the code |

## miro

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `miro-board-file-route.html` | 8 Nov 2026 | PROPOSED 8 Nov 2026 — option B, redrawn as tabs: **Miro app** (default; Download primary, Copy the option) and **Developer access token** (today's dialog), five frames, real dialog CSS, one new element (a two-segment control), eight proposed keys |
| `miro-icon-and-footer-fish.html` | 23 Dec 2026 | IMPLEMENTED 23 Dec 2026 — the website's fish in the report footer and tab icon, and the full-detail fish for the Miro app's two icons; shipped in `7b9e02eb0`. Generated by `miro-icon-and-footer-fish.gen.py` |

_The old sign-in flow's three mockups (`miro-flow.html`, `miro-native-flow.html`, `miro-setup-help.html`) moved to `docs/archive/mockups/` on 8 Nov 2026: the one-click Miro sign-in was archived and the end-user route is now the in-Miro app (`docs/design-miro-in-board-app.md`). Their rows were PROPOSED → IMPLEMENTED (23 and 28 Jun 2026); the developer-token sheet they drew still ships for beta testers._


## move

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `monospace-roles-specimen.html` | 15 Oct 2026 | *unreviewed* — added by `059a66d9`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `move-to-picker-mock.html` | 8 Jul 2026 | SANDPIT — an “interactive send-to picker … **with live toggles** for the three open UX decisions”, drawn as one data point for the browser family. An instrument for choosing, not the thing chosen: a native submenu shipped, not a picker |
| `move-to-spec.html` | 8 Jul 2026 | PROPOSED 8 Jul 2026 · IMPLEMENTED — “the full interaction spec: 2 apps × 2 phases … tagged built/new/risk”. **Move to** ships as a native submenu in both the menu bar and the sidebar context menu (`desktop.menu.project.moveTo`) |

## other

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `agent-scope-v1.html` | 20 Aug 2026 | IMPLEMENTED — “**The mockup is the spec:** six states”, per `design-mcp-*` |
| `background-runs-view-switch-storyboard.html` | 16 Jun 2026 | PROPOSED 16 Jun 2026 · IMPLEMENTED — the storyboard that forced out the view-switch race; `ServeManager.swift` carries the guard (`drainParked`, `restartIfRunning`) |
| `bracket-colour-explore.html` | 24 Feb 2026 | SANDPIT — the colour exploration behind the live-edit signal; “colour explored in …”, per `CSS-REFERENCE.md` |
| `button-catalogue.html` | 31 Aug 2026 | SANDPIT — the button range at a glance; `atoms/button.css` ships |
| `caution-candidates.html` | 16 Nov 2026 | *unreviewed* — added by `47b489ed8`; not yet classified against the code |
| `colour-lab.html` | 11 Nov 2026 | SANDPIT 11 Nov 2026 — the surface colour lab: six surfaces in light and dark on a replica of the three-column window, live sliders, presets sampled from Codex, Claude Code, Finder and Mail, and a screenshot pixel sampler; the dark values it produced shipped in `2cada10ea` |
| `confirm-flash-options.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — overnight options set for the owner's pick; not approved, nothing built. Options A–D for turning `badge-accept-flash` into a shared confirm atom (class only, class + `useConfirmFlash` hook, fold into motion tokens, leave it), with the call-site migration list; recommends B in two commits |
| `control-surface-parity.html` | 2 Jul 2026 | IMPLEMENTED — **approved Jul 2026**; the canonical cross-surface × cross-locale terms |
| `debug-inspector-mockup.html` | 1 Aug 2026 | SANDPIT — debug instrument |
| `desktop-ux-findings-options.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — overnight options set for the owner's pick; not approved, nothing built. Triage of the 22 Mar 2026 desktop review's 13 items at HEAD (8 done, 2 obsolete, 1 elsewhere) and options for the two still open: finding a project in the sidebar, and the pointer over static text |
| `detail-pane-set-options.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — overnight options set for the owner's pick; not approved, nothing built. What is still open of the coherent detail-pane set after `e1665d02c`/`46c17ad30`: a shared StatePane (none / thin wrapper / contract fixture), Stop on the analysing pane, the shoal, the icon family |
| `detail-pane-states.html` | 24 Oct 2026 | PROPOSED 22 Oct 2026 · the spec 24 Oct 2026 · **IMPLEMENTED 24 Oct 2026** (`e1665d02c`, `46c17ad30`) — the owner answered its seven questions (§6) and the copy edits after them; every detail pane as one `ContentUnavailableView` family in five groups. Decisions recorded in `design-detail-panes-catalogue.md` § Decisions — the coherent set; four blocks are generated by `detail-pane-states.gen.py` (regenerate, don't hand-edit them) |
| `desktop-nav-toolbar-rearrangement.html` | 21 Jun 2026 | IMPLEMENTED — “the interactive mockup” accompanying `design-desktop-nav-toolbar-rearrangement.md`; the menu/toolbar arrangement ships |
| `desktop-sidebar-footer-version-feedback.html` | 3 Oct 2026 | PROPOSED 3 Oct 2026 · IMPLEMENTED 3 Oct 2026 (`88622103`) — the sidebar footer: version as plain text, ladybug Send Feedback, the list sliding under a soft edge; plan in `design-desktop-sidebar-footer.md` |
| `desktop-toolbar-and-footer-options.html` | 3 Oct 2026 | *unreviewed* — added by the toolbar rev 3 session; the decision record for `design-desktop-nav-toolbar-rearrangement.md` rev 3. Not classified by its owner |
| `docs-site-mockup.html` | 26 Jun 2026 | PROPOSED 26 Jun 2026 · IMPLEMENTED — self-declared throwaway, but the docs site was built: per-topic Markdown in the website repo’s `docs-src/`, published at bristlenose.app/docs/ |
| `editable-themes-prototype.html` | 1 Aug 2026 | SANDPIT — theme-editing prototype |
| `focus-mode-lab.html` | 4 Aug 2026 | SANDPIT — “Sandpit: real quote-card markup”; Focus Mode itself shipped in 0.24.0 |
| `font-weight-tuner.html` | 22 Feb 2026 | SANDPIT — quote-pop vs UI-chrome weight tuner |
| `form-layout-four-fixes.html` | 16 Nov 2026 | *unreviewed* — added by `47b489ed8`; not yet classified against the code |
| `form-layout-v2.html` | 26 Nov 2026 | *unreviewed* — added by `f8ff331c1` (titled "Miro and FigJam forms"); not yet classified against the code |
| `grid-lanes-quotes.html` | 17 Jun 2026 | PROPOSED 17 Jun 2026 · IMPLEMENTED — the masonry bake-off. **It calls itself a throwaway and that is now wrong**: `display: grid-lanes` ships as progressive enhancement in `theme/organisms/responsive-grid.css`. *Its one linked stylesheet is a dead path (`/report/assets/…`), so it renders bare* |
| `guest-walk-diff.html` | 20 Oct 2026 | SANDPIT — generated morning-page specimen for the working `experiments/guest-walk/` spike; productionisation and the wider QA journey remain proposed. |
| `half-done-study-options.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — overnight options set for the owner's pick; not approved, nothing built. A stopped or failed study at HEAD: what the row says (keep the count vs bare Stopped) and whether a separate fresh-start verb is needed (no new verb / widen Re-analyse… / Start Fresh) |
| `icloud-sync-architecture.html` | 13 Jul 2026 | PROPOSED 2026 · **PARKED** — its design doc opens “**Status: FUTURE MADNESS — parked, not planned**”. The iCloud references in Swift are iCloud *Keychain* (credential sync, settled 18 Aug 2026), a different thing |
| `icon-system-side-by-side.html` | 15 Oct 2026 | PROPOSED 15 Oct 2026 · **IMPLEMENTED 16 Oct 2026** (phases 1–3, the seven picks taken at the reviewers' defaults; the "today" column is now the record of what was replaced, and the generator only rebuilds against a pre-migration tree, e.g. a worktree at `a8333739~`) — the review sheet for `docs/design-icon-system.md`: the improvised SVGs and Unicode chrome (lifted from source) against Lucide 1.49.0 and the SF Symbol for each concept, an ink strip of Lucide strokes beside Inter and SF Pro, live stroke/box/baseline sliders, and per-row picks and notes that export as Markdown. Built by `experiments/icon-system/build_mockup.py`; SF Symbol PNGs render locally into the gitignored `icon-system-sf/` |
| `incremental-analysis-flows.html` | 7 Jul 2026 | IMPLEMENTED — “**Not the spec — the mockup is.**” Incremental analysis shipped in 0.20.0. (Its §7 “modal rejected as friction” rejects one *option inside* the file, not the file) |
| `loading-states.html` | 10 Nov 2026 | *unreviewed* — the loading-state vocabulary (done, working, will exist) on the Sessions grid; the owner has not yet judged it live (`docs/design-loading-states-brief.md`) |
| `microinteractions-options.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — overnight options set for the owner's pick; not approved, nothing built. Live motion demos: restraint (capped bulk-hide stagger, counter flash, global Reduce Motion rule), three motion tokens, or a fuller set; shows how an uncapped 150 ms stagger holds Undo hostage; recommends A |
| `minimise-quote.html` | 4 Dec 2026 | PROPOSED 4 Dec 2026 — a minimise control for a quote card in place of the eye, for the owner's pick; nothing built, data unchanged. The control in four drawings × four states (Mac minimise light, Windows title-bar line, − in a box, house minus; today's eye beside them), a playable minimise/restore with a native motion per surface (genie-like pinch on the Mac, scale-and-fade on Windows) and a reduced-motion cross-fade with the shipped arrival flash, and four places minimised quotes live, each at one/few/many/all and hover: A shelf at the foot of the group (recommended), B pile beside the heading, C tray at the foot of the page (D5), D shade in place. States on A: light/dark, Mac app vs Windows browser, 400 px, keyboard, HTML export. Rejected options kept with reasons; all copy owner-written and flagged. Generated by `minimise-quote.gen.py` from `minimise-quote.html.in` with the whole shipped theme inlined. |
| `minimap-viewport-rect-inset.html` | 7 Nov 2026 | IMPLEMENTED 7 Nov 2026 — the minimap's viewport rect stops where the tick padding stops, symmetric, and clears the scrollbar with the tag sidebar closed; shipped in the same commit, `46c6b4d03` (`organisms/minimap.css`, `organisms/sidebar.css`). |
| `missing-recordings-keep-sessions.html` | 18 Dec 2026 | *unreviewed* — added by `87c404761` with Delete Session; registered 19 Dec 2026 so the gate holds, not yet classified against the shipped sheet (`design-schema-evolution.md` calls it "to be redrawn") |
| `modal-crash-way-out.html` | 24 Oct 2026 | IMPLEMENTED 24 Oct 2026 — dialogs close through Escape or their own buttons and no longer close on backdrop clicks; exit-path fixes shipped across the affected modals in `ea96cd14c`. |
| `palette-gallery.html` | 17 Oct 2026 | IMPLEMENTED 17 Oct 2026 — the gallery accompanied the shipped Catppuccin, Gruvbox, Rosé Pine and Solarized palettes, locale choices and appearance wiring in `32d17eaad`. |
| `platform-transcript-hint-options.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — overnight options set for the owner's pick; not approved, nothing built. Where to say that a Teams/Zoom/Meet recording may already have a transcript (confirm sheet, row door, cover pane + CLI line, pre-run pane), and whether it still pays now that Apple's speech model transcribes first runs |
| `reanalyse-uncounted-curation.html` | 10 Nov 2026 | *unreviewed* — the Re-analyse sheet with uncounted curation (N131, N130) |
| `report-header-fish.html` | 20 Dec 2026 | PROPOSED 20 Dec 2026 — four typographic treatments of the report header with the website's fish in place of the photographic logo, five real project names, light and dark, desktop and phone widths · **owner picked 4 (fish only), 20 Dec 2026** · **IMPLEMENTED 20 Dec 2026** in `7f15aeea8`; generated by `report-header-fish.gen.py` |
| `relaunch-lens-state-options.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 · **owner picked B, 9 Nov 2026**, with the visible Signals card added and Screens returning to its lens only · **IMPLEMENTED 9 Nov 2026** — each lens returns to the element (Quotes the quote, Codebook the code row within the codebook the lens opens on, Sessions the paragraph, Signals the card with nothing about it restored); Project, Screens and Discussion land at the top; the place clears when a run finishes; two toggles joined R89 (`bn-inspector-source` stayed out, project data). Record: `design-workspace.md` 2026-11-09. Decision #182: how much per-lens view state survives a Mac relaunch beyond R89 (nothing more / a finer place through the `last_anchor` seam plus three toggles / whole view per window); recommends B |
| `review-gallery-phase2-3-options.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — overnight options set for the owner's pick; not approved, nothing built. Review Gallery phase 2 (recipe only / recipe + door + named seed / full baton) and phase 3 (hand-written HTML / shipped lazy route / dev-only page with a static-asset scan); recommends B and C |
| `tag-hang-catalogue.html` | 17 Oct 2026 | PROPOSED 17 Oct 2026 — catalogue proposing hanging tag boxes across line-starting tag surfaces; the corresponding production CSS is absent. |
| `quote-transcript-disagree-flag.html` | 2 Nov 2026 | PROPOSED 2 Nov 2026 · SUPERSEDED IN PART 2 Nov 2026 by decision 26 of `design-transcript-editing.md` — variant A (glyph) chosen, the edit applied rather than flagged; follow-up drawn in `transcript-edit-shimmer-popover.html`. |
| `toast-audit-v1.html` | 11 Nov 2026 | SUPERSEDED 11 Nov 2026 — v2 settled the look and the wording; kept as the decision trail (`docs/design-notification-surfaces.md`) |
| `toast-audit-v2.html` | 11 Nov 2026 | *unreviewed* — the toast audit, v2: the owner-reviewed decisions (generated by `toast-audit-v2.gen.py`; `docs/design-notification-surfaces.md`) |
| `transcript-edit-consequences.html` | 24 Oct 2026 | PROPOSED 24 Oct 2026 — surface-by-surface design exploration; `design-transcript-editing.md` records direct word editing as planned, not started. |
| `transcript-edit-shimmer-popover.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — decision 26 of `design-transcript-editing.md`: the shimmer while an edited quote is re-analysed and the popover with its diff, both in the transcript only; three owner questions open. |
| `transcript-quote-gutter.html` | 17 Oct 2026 | PROPOSED 17 Oct 2026 · IMPLEMENTED 17 Oct 2026 — the round-two direction for transcript-to-Quotes/Screens/Discussion marks, margin links and quote lifts; stages 1–3 are built. |
| `transcript-quote-hooks.html` | 17 Oct 2026 | SANDPIT 16 Oct 2026 · SUPERSEDED 17 Oct 2026 by `transcript-quote-gutter.html` — round one's six undecided quote-finding treatments. |
| `transcript-timeline-native-menu.html` | 18 Oct 2026 | PROPOSED 18 Oct 2026 · IMPLEMENTED 18 Oct 2026 — the embedded Mac caret raises a real `NSMenu`, with state/action bridge and tested menu builder (`bd3698ea6`, `7435256f4`). Amended 24 Nov 2026 (0.48.0, `1ae55ae98`, `945e64394`): the menu's detail group lists only levels the session can draw and is left out when only Compact can; `timeline-state` carries `most`. |
| `transcript-timeline-toggle.html` | 17 Oct 2026 | PROPOSED 17 Oct 2026 · IMPLEMENTED 17 Oct 2026 — iteration two's split control and 2/3/5-lane chooser ship as `TimelineSplit.tsx` (`15aa12ad6`). Amended 24 Nov 2026 (0.48.0, `1ae55ae98`, `945e64394`): the chooser offers only levels the session can draw (none when only Compact can), Compact's hint names only the lanes present, and the reading window draws over every lane with its drag grip underneath. |
| `transcript-quote-extent.html` | 6 Nov 2026 | PROPOSED 4 Nov 2026 — hovering a quote on the transcript keylines the whole stretch the model considered and lifts only the words the cleaned quote used; the View ▸ Show / Hide Quote Edits item that would reveal it shipped parked behind a flag in `268213225` (`design-quote-edits-view.md`), the drawing itself is not built. |
| `ingest-refusal-surfaces.html` | 19 Aug 2026 | IMPLEMENTED — ingest refusals surface as named reasons |
| `ingest-unreadable-files-states.html` | 6 Nov 2026 | PROPOSED 6 Nov 2026 · IMPLEMENTED 6 Nov 2026 — what the row and the popover say for a file in an offered format that could not be used (a refusal with a reason) and for a stray format (left alone, a quiet footer); shipped in the same commit, `849b49dab` (`PipelineSummary.swift`, `ProjectDiagnosticPopover.swift`). |
| `journey-chain-stress-test.html` | 23 Feb 2026 | PROPOSED 23 Feb 2026 · IMPLEMENTED — journeys ship. *Linked theme CSS was repaired 3 Sep 2026 (see README); it rendered unstyled before that* |
| `keycap-gallery.html` | 19 Jul 2026 | SANDPIT — keycap rendering gallery |
| `lead-sentence-playground.html` | 31 Aug 2026 | SANDPIT — lead-sentence instrument |
| `llm-availability-exposure.html` | 3 Sep 2026 | PROPOSED 3 Sep 2026 — the tier argument for exposing LLM availability. Superseded in substance by `codebook-llm-state-matrix.html` §6, which settles that the control never changes; kept for the reasoning and the surface inventory |
| `measure-aware-leading.html` | 15 Mar 2026 | PROPOSED 15 Mar 2026 — line-height varying with column width (Bringhurst §2.1.2). **Not built**: the `--bn-text-*-lh` tokens are still fixed per size |
| `mini-heatmaps-dashboard.html` | 19 Mar 2026 | PROPOSED 19 Mar 2026 — **not built on the Dashboard**. Heatmaps ship on the Signals lens instead; no decision recorded either way, so this is an idea that went elsewhere rather than one that was refused |
| `mockup-analysis.html` | 10 Feb 2026 | PROPOSED 10 Feb 2026 · IMPLEMENTED — the Signals lens ships |
| `mockup-autocode-lifecycle.html` | 3 Sep 2026 | PROPOSED 19 Feb 2026 · SUPERSEDED 29 Aug 2026 by `codebook-v2-autocode-button.html` — a nine-step storyboard of the v1 flow, where importing a codebook and coding with it were separate acts; 0.29.0 made Install *be* apply |
| `mockup-checkbox-options.html` | 28 Feb 2026 | SANDPIT — checkbox style options, side by side |
| `mockup-codebook-badges.html` | 7 Feb 2026 | PROPOSED 7 Feb 2026 · IMPLEMENTED — v5 “final decisions”; `Badge.tsx` ships |
| `mockup-codebook-default-uxr.html` | 19 Feb 2026 | PROPOSED 19 Feb 2026 · SUPERSEDED 29 Aug 2026 by `codebook-v2-prototype.html` — the v1 codebook *picker*, replaced by Browse Library |
| `mockup-codebook-garrett.html` | 19 Feb 2026 | PROPOSED 19 Feb 2026 · SUPERSEDED 29 Aug 2026 by `codebook-v2-prototype.html` — as above |
| `mockup-codebook-norman.html` | 19 Feb 2026 | PROPOSED 19 Feb 2026 · SUPERSEDED 29 Aug 2026 by `codebook-v2-prototype.html` — as above |
| `mockup-codebook-panel.html` | 7 Feb 2026 | PROPOSED 7 Feb 2026 · IMPLEMENTED · **ABANDONED 29 Aug 2026** — this is `CodebookPanel`, the v1 codebook lens, deleted in `baa1aa0e` when v2 became the lens. Built, shipped for months, then removed |
| `mockup-delete-button.html` | 9 Feb 2026 | PROPOSED 9 Feb 2026 · IMPLEMENTED — `Badge` `variant="deletable"` ships |
| `mockup-desktop-rail-removal.html` | 27 Jun 2026 | PROPOSED 27 Jun 2026 · IMPLEMENTED — cited by `frontend/CLAUDE.md` for “Desktop embedded: rails removed” |
| `mockup-discussion-evidence-strength.html` | 26 Jul 2026 | PROPOSED 26 Jul 2026 — evidence-strength treatment for the unbuilt discussion lens |
| `mockup-discussion-guide-distillation.html` | 26 Jul 2026 | PROPOSED 26 Jul 2026 — guide distillation for the unbuilt discussion lens; two US-federal examples |
| `mockup-discussion-heading-options.html` | 26 Jul 2026 | PROPOSED 26 Jul 2026 — heading options for the unbuilt discussion lens (see `mockup-discussion-lens.html`) |
| `mockup-discussion-lens.html` | 26 Jul 2026 | PROPOSED 26 Jul 2026 — “UX is mockup-proven”, but `design-discussion-lens.md` is `status: pending` and says in terms there is “no shipped reality to reconcile against”. There is no discussion lens in the code |
| `mockup-header-redesign.html` | 28 Feb 2026 | PROPOSED 28 Feb 2026 — the mockup for `design-breathing-logotype.md`. **Not built**: nothing in the theme, frontend or desktop implements a breathing logotype |
| `mockup-minimap-columns.html` | 26 Jul 2026 | SANDPIT — “multi-column **prototype** — detection + N-column redraw + single/multi A/B”; the minimap itself ships |
| `mockup-minimap.html` | 10 Mar 2026 | PROPOSED 10 Mar 2026 · IMPLEMENTED — the minimap ships as column 4 of the sidebar grid |
| `mockup-native-feedback-window.html` | 10 Jul 2026 | IMPLEMENTED — `FeedbackSheet.swift` + `FeedbackSubmission.swift` ship |
| `mockup-pii-wiring-spec.html` | 26 Jul 2026 | IMPLEMENTED — the Privacy tab + failure surface wiring; PII removal is stage 7 and the Settings pane ships. (Two *config* keys named in `config.py` remain unimplemented — `pii_llm_pass`, `pii_custom_names` — and now fail loudly rather than warn) |
| `mockup-privacy-settings.html` | 26 Jul 2026 | IMPLEMENTED — the privacy Settings pane ships |
| `mockup-proposed-badge-actions.html` | 22 Feb 2026 | PROPOSED 22 Feb 2026 · IMPLEMENTED — the badge action pill ships; see `docs/design-badge-action-pill.md` |
| `mockup-signal-cards.html` | 26 Jul 2026 | SANDPIT — signal card variants; signal cards ship on the Signals lens |
| `mockup-tag-count-zero-suppression.html` | 2 Jul 2026 | SANDPIT — “**sandbox to reproduce the decisions**”, real theme CSS over real project data; the CSS trap it documents is in CLAUDE.md |
| `mockup-tag-placement.html` | 7 Feb 2026 | SANDPIT — tag placement comparison |
| `mockup-toolbar.html` | 7 Feb 2026 | PROPOSED 7 Feb 2026 · IMPLEMENTED — the Toolbar island ships |
| `mockup-transcript-annotations.html` | 26 Jul 2026 | IMPLEMENTED — `theme/js/transcript-annotations.js` ships (in the frozen vanilla renderer, now a sealed byproduct) |
| `moderator-question-pill.html` | 23 Feb 2026 | PROPOSED 23 Feb 2026 · IMPLEMENTED · **PARKED 5 Aug 2026** — built and tested, then withheld as not intuitive enough. Flag `moderatorQuestionPill: false`; revisit conditions in `docs/design-moderator-question-pill.md`. Do not delete the code and do not re-propose the idea |
| `native-colour-alignment.html` | 2 Jul 2026 | IMPLEMENTED — the Apple-blue seam alignment shipped |
| `nightfall-focus.html` | 9 Jul 2026 | PROPOSED 2026 · **SUPERSEDED** — named a “superseded mockup” in its own design doc; hand-rolled rather than on the theme |
| `notify-status-row.html` | 2 Dec 2026 | PROPOSED 2 Dec 2026 · IMPLEMENTED 2 Dec 2026 — Settings ▸ General's notification row reports macOS's permission (Turn On… / On / Off + Open System Settings) instead of a switch; spec `design-run-banner.md` § The Settings row |
| `ollama-setup-popovers.html` | 3 Jun 2026 | PROPOSED 3 Jun 2026 · IMPLEMENTED — cited three times across the design docs; `OllamaDownloadPill.swift` ships |
| `person-actions-everywhere.html` | 27 Aug 2026 | IMPLEMENTED — person actions ship across surfaces |
| `perceived-wait-partial-report.html` | 4 Nov 2026 | PROPOSED 4 Nov 2026 — candidate 1 of `design-perceived-wait.md`: a partial Quotes lens says so; for owner scrutiny, not a spec |
| `perceived-wait-run-banner.html` | 6 Nov 2026 | PROPOSED 6 Nov 2026 — candidate A of `design-perceived-wait.md`: the run-finished and didn't-finish banner, the Settings switch (superseded 2 Dec 2026 by `notify-status-row.html`), a state diagram and an architecture diagram; for owner scrutiny, not a spec |
| `progressive-lenses-replay.html` | 15 Oct 2026 | *unreviewed* — added by `68c38db2`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `quote-emphasis.html` | 17 Dec 2026 | PROPOSED 17 Dec 2026 — the phase 0 mockup for `design-quote-emphasis.md` (bold, italic and highlight inside a quote): edit, at-rest and Format-menu gestures, every surface and sink, a highlight picker, all palettes; added by `8ff2b4a4a`; nothing built, parked for build; generator `quote-emphasis.gen.py` |
| `quote-card-layout-lab.html` | 15 Oct 2026 | *unreviewed* — added by `89efd0a9`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `quote-grouping-control-lab.html` | 15 Oct 2026 | *unreviewed* — added by `c3f077da`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `quote-grouping-sidebar.html` | 15 Oct 2026 | *unreviewed* — added by `c3f077da`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `quotes-left-out-mac.html` | 3 Nov 2026 | IMPLEMENTED 3 Nov 2026 — option C (a popover line) with the owner's choice that a left-out quote counts as Done with warnings; `10521b7f1`, unreleased. Options A and B not taken |
| `quotes-spatial-arrow-nav.html` | 4 Aug 2026 | IMPLEMENTED — `utils/spatialNav.ts` ships (0.25.0) |
| `reanalyse-sheet-pixels.html` | 22 Aug 2026 | IMPLEMENTED — the re-analyse sheet ships on the Mac |
| `release-machine-paths.html` | 23 Aug 2026 | IMPLEMENTED — “companion mockup” to `design-release-machine.md`; `scripts/release.sh` ships |
| `report-freshness-banner.html` | 3 Sep 2026 | PROPOSED 2026 — **not built**. (The “freshness” in `ServeManager`/`AgentActivity` is the MCP tool-call window, an unrelated thing) |
| `responsive-quote-grid.html` | 19 Feb 2026 | IMPLEMENTED — “the **original grid**”, against which `grid-lanes-quotes.html` was the masonry bake-off. Interactive, with a slider and HUD, so it doubles as an instrument |
| `review-gallery.html` | 22 Oct 2026 | PROPOSED 22 Oct 2026 — one place to see every changed surface in the state that shows the change: a DEBUG Mac window (§1–§2) and a `serve --dev` web page with a fault bar (§3). **Being built, Phase 1 (22 Oct 2026):** the Mac window only — Diagnostics ▸ Review Gallery (`ReviewGalleryView.swift`, `ReviewGalleryRegistry.swift`), `#if DEBUG` only, never the `.dmg` beta or the App Store. The web page (§3) is not built. |
| `screens-context-menu.html` | 15 Oct 2026 | *unreviewed* — added by `3725a938`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `screens-leader-styles.html` | 15 Oct 2026 | *unreviewed* — added by `73e438ff`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `screens-lens-speculative.html` | 15 Oct 2026 | *unreviewed* — added by `4de689bf`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `screens-lens.html` | 15 Oct 2026 | *unreviewed* — added by `3bb48f25`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `screens-shot-size-playground.html` | 15 Oct 2026 | *unreviewed* — added by `2aae59c7`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `settings-accounts-generalised.html` | 18 Aug 2026 | IMPLEMENTED — Settings ▸ Accounts ships |
| `shimmer-tuner.html` | 19 Jul 2026 | SANDPIT — shimmer-animation tuner |
| `sparkline-explore.html` | 12 Feb 2026 | PROPOSED 12 Feb 2026 · IMPLEMENTED — sentiment sparklines ship |
| `tab-bar-wrap-lab.html` | 15 Oct 2026 | *unreviewed* — added by `5f3dffdf`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `tentative-bars.html` | 19 Mar 2026 | PROPOSED 19 Mar 2026 · IMPLEMENTED — the two-tone `MicroBar` ships (`tag-micro-bar-tentative`), pale tentative + solid accepted, with “N tentative + M accepted” on hover |
| `tooltip-gallery.html` | 22 Feb 2026 | SANDPIT — “6 variants (A–F) with interactive comparison and dark mode toggle”; **variant D was chosen**, per CLAUDE.md |
| `tooltip-gallery-v2.html` | 26 Nov 2026 | *unreviewed* — added by `f8ff331c1`; iteration 2 of `tooltip-gallery.html` ("Floating surfaces"); not yet classified against the code |
| `transcription-diagnostics.html` | 15 Oct 2026 | *unreviewed* — added by `16650c90`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `transcription-settings-states.html` | 13 Nov 2026 | *unreviewed* — added by `7147cf989`; not yet classified against the code |
| `typography-comparison.html` | 15 Feb 2026 | PROPOSED 15 Feb 2026 · IMPLEMENTED · SUPERSEDED — as above |
| `app-icon-directions.html` | 26 Sep 2026 | *unreviewed* |
| `edit-affordance-states.html` | 22 Sep 2026 | *unreviewed* |
| `project-condition-poc.html` | 28 Sep 2026 | *unreviewed* |
| `search-flow.html` | 29 Sep 2026 | *unreviewed* — landed with `92e7ff0` (the federated-search proposal); not yet classified against the code |
| `search-ideas.html` | 29 Sep 2026 | *unreviewed* — landed with `92e7ff0`; not yet classified against the code |
| `toolbar-search.html` | 29 Sep 2026 | *unreviewed* — landed with `92e7ff0`; not yet classified against the code |
| `transcript-paragraph-capitalisation.html` | 6 Oct 2026 | PROPOSED 6 Oct 2026 · IMPLEMENTED 8 Oct 2026 — four ways to draw a transcript paragraph's first letter; the owner chose **C** (a capital where a sentence begins, display only, `::first-letter` following the session's `lang`). `utils/sentenceStart.ts`; measured on 3,237 real paragraphs in `experiments/paragraph-case/`. Unreleased at 8 Oct. |
| `transcript-readability-versions.html` | 8 Oct 2026 | *unreviewed* |
| `quotes-display-options.html` | 3 Nov 2026 | PROPOSED 3 Nov 2026 — the Display popover (layout, density, break long paragraphs, focus) on 31 real Talismanic quotes, beside a line-break lab (placement, thought-length slider, blind labelling, compare and scoring). The lab half is a SANDPIT; the design of record is `design-display-preferences.md`. |
| `quote-edit-breaks.html` | 21 Nov 2026 | IMPLEMENTED 21 Nov 2026 — the shipped quote card (built from `c5de7d0f2`) beside the proposal for editing a quote drawn as paragraphs, both live React, with every key listed under each and the differences marked. Built into the real card the same day; the page stays as the before/after record. Spec: `design-quote-editing.md` §12a. |
| `display-popover-variants.html` | 3 Nov 2026 | SANDPIT — the Display popover's Layout, Density, Break and Focus Mode rows as five Mac variants (Battery-style icon rows, segmented with icons, plain menu rows, tiles, a density slider) and a web menu with icons, light and dark. A range to choose from, not a design. The owner picked: Layout as Battery-style icon rows, Density as a slider with a small A and a big A at its ends and the three words underneath, Break and Focus Mode as plain rows with a tick on the left; that is what `DisplayPopover.swift` draws. The design of record is `design-display-preferences.md`. |
| `ux-picks-7-nov-review.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — the morning review aid for the overnight options set: one card per open question (state at HEAD, options, recommendation, the owner's calls) linking the ten `*-options.html` mockups, plus the items already settled. A review aid, not a spec |
| `whisper-delivery-states.html` | 18 Nov 2026 | *unreviewed* — added by `ddbe9b51a`; not yet classified against the code |
| `whisper-first-wait-options.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — overnight options set for the owner's pick; not approved, nothing built. What is left of the first-run Whisper wait after the early background download (`fc2fea73f`) and Apple-first transcription: honest progress on the cover pane, a sample study, a Welcome link; recommends A and closing the row |
| `zoom-per-person-tracks-popover.html` | 16 Nov 2026 | *unreviewed* — added by `47b489ed8`; not yet classified against the code |

## snap

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `snap-icon-fish-placement.html` | 23 Dec 2026 | IMPLEMENTED 23 Dec 2026 — the Snap Store icon's fish measured against the shipped Mac icon (Icon Composer draws the layers at ×0.797, so the first Snap candidate's fish was ~1.25× the Mac's) and five placements, (a) current through (e) optically centred, at 512/256/64 px on light and dark grounds. The owner picked (b), the Apple grid with the Mac's fish-to-body share; it is `FISH_ON_GRID` in `snap-store-page.gen.py` and the icon live in the store. Generated by `snap-icon-fish-placement.gen.py` |
| `snap-store-page.html` | 23 Dec 2026 | IMPLEMENTED 23 Dec 2026 — the Snap Store listing as proposed and then published: summary, description, icon (b), banner, categories and screenshots 7, 1, 6b, 2, 4 (all live on the store dashboard, 23 Dec). The assets the store carries are in `snap-store-page/`. Generated by `snap-store-page.gen.py` |

## out-of-credit

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `out-of-credit-ux.html` | 15 Jul 2026 | PROPOSED 14 Jul 2026 · IMPLEMENTED 14 Jul 2026 — **design of record** for the out-of-credit pill and popover; §3 settled that reaching for AutoCode while out of credit gets nothing new |

## notebook

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `notebook-lens.html` | 3 Dec 2026 | PROPOSED 3 Dec 2026 — the Notebook lens, playable: editor, outline, add from Quotes, video in place, the Publish hand-off and the proposed Post to Slack sheet. Generated by `notebook-lens.gen.py` from the theme CSS and the icon map; plan `docs/design-notebook.md` |
| `new-badge-led-decay.html` | 3 Dec 2026 | *unreviewed* — landed with `e4621c281` (the new-material marker); not yet classified |

## people

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `redaction-indicator.html` | 13 Sep 2026 | *unreviewed* — added by `a4c51086` ("the report says when it was redacted"); called "the decided design" by `docs/design-redact-pii.md:1330`. `piiRedactedAction` exists in the locales, so something shipped; whether it is this has not been checked. |
| `people-lens-scopes.html` | 27 Aug 2026 | IMPLEMENTED — the people lens ships |
| `people-provenance-paths.html` | 19 Aug 2026 | SANDPIT — provenance-path diagrams for the people lens |
| `moderator-identity-failure-states.html` | 1 Oct 2026 | PROPOSED 1 Oct 2026 — a code-truth report, not a design: frames F1–F12 draw the `m1`/`o1` collision as it ships at `1446e4d` (each cites the file that draws it); frames D1–D4 draw `design-people.md` §E decision 1 / §B9 / §B10 and are **superseded within the file** by Part 5b (same day): frames E1–E8 draw route C as decided with the owner on 1 Oct 2026 — unknown stored as unknown (`session_speakers.person_id` nullable, `m?`), identities minted on platform evidence or a pick, the shipped `.badge-proposed` treatment for proposed slots, `people.yaml` retired as a store. **Not built.** Sibling of `person-actions-everywhere.html` bench 9; the two IMPLEMENTED rows above it are wrong (no People route, zero `onContextMenu` handlers at HEAD) and are listed as gap G17 in the report. Part 5b's E-frames are **superseded for pixels** by `moderator-identity-iteration-2.html` (same day); the decisions and the argument stand here |
| `moderator-identity-iteration-2.html` | 1 Oct 2026 | PROPOSED 1 Oct 2026 — route C in real pixels: the shipped theme CSS inlined verbatim (index.css order, each block headed by its source path and line range) and only shipped strings and idioms; frames R1–R14 are slot state × surface (Sessions grid, the picker, the inline editor, transcript header + roles line, session sidebar, Project lens line, export, MCP overview, a migrated study, the Mac). New and flagged in the chrome bars: three lines of composition CSS, four strings the owner writes, the session `moderator` key on the MCP overview. Found by drawing: the shipped pill overhangs onto the name in the grid (R3). Supersedes the invented UX in `moderator-identity-failure-states.html` Part 5b (origin chips, hand-rolled menu, approximated type) for anything about pixels. **Not built.** Delivery plan: `design-people.md` §H H9 |
| `moderator-identity-picker-v3.html` | 3 Oct 2026 | PROPOSED 3 Oct 2026 — the picker of `design-people.md` § UX iteration 3 (no grid ticks, a dotted ring while proposed, the tick and Enter-to-confirm inside the picker, role segments, a field for someone new), web frames on the shipped classes beside a CSS Mac column, plus a Calibration bench of real AppKit renders that found that column wrong in three places. The Mac column is **superseded for pixels** by Diagnostics ▸ Picker Lab (`PickerLabView.swift`), where the owner then revised the tick (the menu's own) and the new-person row (the next badge, `p7`) and set the native popover's hybrid (pull-down menu metrics, the house `SpeakerBadgeView`). **Not built.** |
| `person-picker-tick-options.html` | 6 Oct 2026 | PROPOSED 6 Oct 2026 — the web picker's current-answer tick, five candidates at true size on the shipped classes (the `✓` character as shipped; the character at caption size; three drawn checks), a pixel-true magnifier, and the new-person placeholder upright against italic. Owner's feedback: the shipped tick is too big and ugly. The native popover's tick is a sizing defect, not a choice, and the native placeholder comparison belongs in Picker Lab. Context: `design-people.md` §J8 point 8. **Not built.** |
| `person-picker-decided-states.html` | 6 Oct 2026 | PROPOSED 6 Oct 2026 — the owner's §J8 answers (points 8–10) drawn on the shipped picker, grid and transcript classes, with the house check from `Icon.tsx`. An unknown speaker opening in the new-person field (upright and italic hint); type-ahead landing on an existing person to prevent duplicates; the hover ✕ and rename in place on a known speaker; browsing another role's list without changing anything; two unknown moderators lettered `mA?` and `mB?` in the grid and the transcript. Codes follow Phase 1. Each frame's chrome bar names what is new. **Partly built in 0.35.0 (7 Oct 2026):** the new-person field, the hover ✕, rename in place, browsing another role, `mA?`/`mB?`, and §7's Session \| Paragraph scope switch with its New moderator row (`design-people.md` §J8, §K6). |
| `moderator-lifecycle-proposals.html` | 1 Dec 2026 | PROPOSED 30 Nov 2026 · Stage 1 (P1 + P4 + P6) IMPLEMENTED 1 Dec 2026 — an interactive replay of the owner's report (New moderator clicked from a paragraph's badge leaves empty, unremovable moderators), on the shipped theme CSS (regenerated by its `.gen.py`) and shipped strings, with a switch per proposal P1–P6 of `design-people.md` §L and presets for the combinations. The Stage 1 preset is what ships (§L5, §L7); P2 (name it as you make it) is still a proposal, P3 and P5 are alternatives not taken |

## pipeline

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `damaged-files-re17.html` | 22 Oct 2026 | PROPOSED 22 Oct 2026 · IMPLEMENTED 22 Oct 2026 — damaged manifests/projects register handling and disclosure ship with `DamagedFilesTests` (`7d048c3cd`); the last-good manifest copy remains parked. |
| `pipeline-popover-rolling-log.html` | 22 Aug 2026 | PROPOSED 22 Aug 2026 — the deferred “Future direction” appendix of the popover doc: rolling logs / collapsing phase itinerary. Not built |
| `pipeline-popover-sizing.html` | 22 Aug 2026 | IMPLEMENTED — `ProjectDiagnosticPopover` owns its own size, per this |
| `report-crash-repeat.html` | 24 Oct 2026 | PROPOSED 24 Oct 2026 — owner-decided but not built: a whole-report crash that survives retry should offer the problem-report feedback journey. |

## provider

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `any-llm-cli-session.html` | 23 Oct 2026 | IMPLEMENTED 23 Oct 2026 — the built v1 CLI sessions for `design-any-llm.md`; configure/use/readiness/failure wording and the sixth-provider path ship, with review fixes in `64e9a6d59`. |
| `any-llm-model-tradeoffs.html` | 23 Oct 2026 | SANDPIT — benchmark/decision instrument plotting thirteen same-study model runs against Sonnet's measured noise floor; it informs `design-any-llm-models.md`, not a product surface. |
| `done-with-warnings-mac-row.html` | 12 Nov 2026 | IMPLEMENTED 11 Nov 2026 — the Mac row and popover for a run that finished with warnings, each row saying why; the warning row names the Discussion tab as the sidebar does (12 Nov). |
| `reanalyse-nothing-to-lose.html` | 12 Nov 2026 | IMPLEMENTED 12 Nov 2026 — the Re-analyse sheet always asks, and draws no list when nothing is counted; counts only names a researcher confirmed (N130, `d020cfc4a`). |
| `azure-connection-states.html` | 19 Nov 2026 | PROPOSED 12 Nov 2026 (banner 19 Nov: points at `azure-scenarios.html` for what ships, lists what changed), revised 13 Nov (owner: provider label "Azure", a Details button opening the existing diagnostic popover, 660pt window to scale) — connecting an Azure deployment: findings, who holds what, the connection checks, 20 Mac Settings pane states, six CLI sessions, in Microsoft's words |
| `azure-d4-and-deployment.html` | 26 Nov 2026 | PROPOSED 26 Nov 2026 — D4 (the Settings pane saying "Not connected" in place of "Invalid key") and the wrong-deployment run (today's sidebar row and popover beside options A and B), native renders for the owner's call (`899cbe3f0`); generated by `experiments/azure-scenarios/render_proposals.py`, regenerate rather than hand-edit; lifecycle beyond that *unreviewed* |
| `azure-decision-consequences.html` | 19 Nov 2026 | PROPOSED 13 Nov 2026 (banner 19 Nov, as above) — what each open Azure decision changes for the researcher: nine frames (Model row, key leaving Azure, key in the wrong field, a saved long URL, a failure deep in a run, popover headline, CLI record under -v, where the endpoint came from, the rename) and an index of the 40 open questions; draft copy, not owner-approved; built by a side session, rescued from branch `worktree-agent-abd8e68c48a67268e` |
| `azure-scenarios.html` | 19 Nov 2026 | IMPLEMENTED 19 Nov 2026 — generated, not drawn: every Azure state a researcher meets, Mac and CLI side by side (and the web refusals), from the running code by `experiments/azure-scenarios/capture.py` + `render.py`; CLI frames are the CLI's own output against a local fake Azure with real Azure bodies, Mac frames place shipped strings in the state the Swift code picks (two real screenshots of the shipped 0.46.0 pane); before/after where a fix changed a frame. Regenerate, never hand-edit |
| `apple-first-first-run.html` | 19 Oct 2026 | PROPOSED 18 Oct 2026 · IMPLEMENTED 18 Oct 2026 · enabled by default 22 Oct 2026 — the Apple-first/Whisper-next first-run slice ships behind default-on kill switches; `design-apple-first-transcription.md` records remaining work. |
| `provider-problem-surface.html` | 6 Nov 2026 | PROPOSED 2 Nov 2026 · IMPLEMENTED 2 Nov 2026 — where a provider problem shows: the toolbar pill, its popover copy and the ladder (sections A–H, the network-blocks pill last). The native pill ships at the toolbar's status placement (`ProviderProblemPill.swift`, `6bc0c7935`), lit by the sidecar's own refusals since `f49cf2ff9`; the forced states are Debug-only. |
| `provider-status-glyph-vocabulary.html` | 3 Sep 2026 | PROPOSED 7 Jun 2026 · SUPERSEDED 7 Jun 2026 by `LLMProvider.swift` — explored three treatments for the provider dot; a fourth shipped (colour + an always-visible localised label). Six `ProviderStatus` cases ship, this names five. The a11y reasoning stands |

## release-train

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `release-train-marey.html` | 5 Sep 2026 | PROPOSED 5 Sep 2026 — sketch A of three for the build-and-release "watching GUI": Marey/Ibry train chart, stations across (build → gates → tag → channels), time down, one polyline per release; effort is the slope. Options in `docs/design-release-train-dashboard.md` |
| `release-train-board.html` | 5 Sep 2026 | PROPOSED 5 Sep 2026 · IMPLEMENTED 5 Sep 2026 as `scripts/release-board.template.html` + `scripts/release-board.py` (the channel count is read from `project.conf`, not written anywhere) — sketch B: one fixed 16" screen (1728×1117), build stack left, nine channel cards right, irreversible line between, event log + activity strip along the bottom. Grid of grids, no scrolling |
| `release-train-scroll.html` | 5 Sep 2026 | PROPOSED 5 Sep 2026 — sketch C: long scrolling page, time down to scale (1 px = 6 s), swimlanes by architecture chunk, every bar anchored to the event line that emitted it; gaps are waiting |

## research-agent

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `research-agent-publisher-v2.html` | 22 Nov 2026 | PROPOSED — Tier 1 sketch of the native Mac publish flow after review: File ▸ Publish…, what to make chosen first, a request to IT with no research in it, publish into a research agent picked by address and owner, one review step for every publish, agent pack via save panel, per-project person to ask and end date. Owner questions A, E, J and P8 open (`docs/design-research-agent.md` §9). |
| `research-agent-publisher.html` | 22 Nov 2026 | PROPOSED 22 Nov 2026 · SUPERSEDED 22 Nov 2026 by `research-agent-publisher-v2.html` — a six-reviewer pass found it emailed participant quotes to IT inside the first hand-off, published unattended after IT approval, skipped review on republish, put an HTML report into Publish beside Export, and said "Studies" where the app says Project. |
| `research-agent-it-handover.html` | 22 Nov 2026 | PROPOSED — Tier 1 sketch for `docs/design-research-agent.md`: the IT admin's flow, from a researcher's request to end of life (scenarios I1–I9, P6, P7). Unreviewed copy; implementation parked. |
| `research-agent-team-member.html` | 22 Nov 2026 | PROPOSED — Tier 1 sketch for `docs/design-research-agent.md`: the asker's experience in Teams-, Slack-, Figma Make- and Claude-like stand-ins (scenarios A1–A11), plus agent pack vs research agent. Unreviewed copy. |

## sessions

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `sessions-grid-playground.html` | 6 Aug 2026 | SANDPIT · design settled 6 Aug 2026 — the width-at-three-widths instrument behind the Sessions grid |
| `sessions-popover-navigation.html` | 14 Aug 2026 | IMPLEMENTED — the native session switcher replaced the embedded left panel (0.25.0) |
| `session-tapestry.html` | 6 Oct 2026 | *unreviewed* — first sketch of the session timeline (`experiments/session-tapestry/README.md`) |
| `session-tapestry-scale.html` | 6 Oct 2026 | SUPERSEDED 12 Oct 2026 by `docs/design-progressive-lenses.md` §4.6 and `tapestry-zoom-taper.html` — its rule (fit the longest session, clamp to 1–4 s/px) was replaced by fitting the shortest kept session with a short-session taper (`utils/tapestryScale.ts`). |
| `sessions-timeline-strip.html` | 17 Oct 2026 | IMPLEMENTED 17 Oct 2026 — the session timeline strip, motion and per-visit flags are documented as built (`c1ba9dcfc`) and ship through the session-tapestry implementation. |
| `tapestry-zoom-scale.html` | 10 Nov 2026 | *unreviewed* — the timeline zoom scale |
| `tapestry-zoom-taper.html` | 10 Nov 2026 | IMPLEMENTED 9 Nov 2026 — the timeline zoom taper that opens the Sessions grid at a readable scale (`docs/design-progressive-lenses.md` §4.6.1, `utils/tapestryScale.ts`). |

## sidebar

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `project-get-info.html` | 16 Nov 2026 | *unreviewed* — added by `fd603f9ac`; not yet classified against the code |
| `sidebar-activity-indicators.html` | 22 Oct 2026 | PROPOSED 14 Jun 2026 · IMPLEMENTED — `ProjectRowActivityIndicator.swift` ships; its “In iCloud” row and cloud legend entry are **not** (removed 22 Oct 2026, `docs/design-cloud-files.md`) |
| `sidebar-all-tabs-v1.html` | 18 Mar 2026 | PROPOSED 18 Mar 2026 · SUPERSEDED 18 Mar 2026 by `sidebar-all-tabs-v2.html` — first iteration |
| `sidebar-all-tabs-v2.html` | 18 Mar 2026 | PROPOSED 18 Mar 2026 · SUPERSEDED 18 Mar 2026 by `sidebar-all-tabs-v3.html` — second iteration |
| `sidebar-all-tabs-v3.html` | 18 Mar 2026 | PROPOSED 18 Mar 2026 · SUPERSEDED 19 Mar 2026 by `sidebar-all-tabs-v4.html` — third iteration |
| `sidebar-all-tabs-v4.html` | 19 Mar 2026 | PROPOSED 19 Mar 2026 · IMPLEMENTED — last of four iterations. *Linked theme CSS repaired 3 Sep 2026* |
| `sidebar-failure-labels.html` | 15 Nov 2026 | *unreviewed* — added by `5d44247ec`; not yet classified against the code |
| `sidebar-seam-window-edge.html` | 2 Sep 2026 | IMPLEMENTED — cited from `SeamLabView.swift`’s own source comment; the seam lab ships |
| `sidebar-status-roll.html` | 30 Oct 2026 | PROPOSED 30 Oct 2026 — one subtitle line that rolls or crossfades between two concurrent idle jobs (Screens + Signals), with a prior-art table and costs; owner 30 Oct 2026: leans to the roll (5 s dwell, pause on hover, shimmer kept), **no count** ("+1" rejected: a second job with nothing to open). My recommendation was the fixed order; iteration 3 (30 Oct 2026) specifies the owner's rules: every state is flagged holds or rolls (errors, acknowledgements and the run hold; warnings, info, Screens and Signals roll), nine rules R1-R9, a hold-or-roll table per state, eight scripted scenarios, tooltip lists everything running, 3-line cap, 2 s floor, shimmer after settle, silent finish (the count variant was dropped); the build plan is `docs/design-sidebar-status-roll.md` (W0 spike first; not approved to build); the roll is not decided or built, and would amend `design-desktop-project-status.md` §5 |
| `sidebar-status-vocabulary.html` | 27 Aug 2026 | IMPLEMENTED — `ProjectCellSpec` / `ProjectSubtitle` carry this vocabulary |
| `sidebar-tidyup-before-after.html` | 14 Aug 2026 | SANDPIT — a before/after comparison of the sidebar tidy-up |

## signal

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `signal-card-expanded.html` | 23 Feb 2026 | PROPOSED 23 Feb 2026 · IMPLEMENTED — signal cards ship on the Signals lens |
| `signal-elaboration.html` | 23 Feb 2026 | PROPOSED 23 Feb 2026 · IMPLEMENTED — `server/elaboration.py` ships |
| `signals-sidebar-row-layouts.html` | 31 Aug 2026 | SANDPIT — row-layout options for signals in the sidebar |
| `signal-card-playground.html` | 12 Sep 2026 | SANDPIT — signal-card variants ahead of the 13 Sep lens overhaul; its outcomes shipped in `aacf3e88` / `54fdc615` |
| `signal-card-valence.html` | 13 Sep 2026 | PROPOSED 13 Sep 2026 · **PARKED** — eleven candidate valence treatments over 34 real elaborated cards. Not rejected: the 20 Sep session deferred valence until the card's own problems were fixed, and `signal.pattern` still arrives on the wire so nothing has to be regenerated. `experiments/signal_valence/` rebuilds it |
| `signal-card-valence-wall.html` | 13 Sep 2026 | SANDPIT — the density wall for the above; an instrument, not a design |
| `signal-card-options.html` | 19 Sep 2026 | PROPOSED 19 Sep 2026 · **SUPERSEDED** 20 Sep 2026 by `signal-card-design-a.html` — the options menu: 10 sections, 29 labelled alternatives over real data. Every decision in `design-signal-card.md` §2 was taken from it, so it is the *record of what was rejected* and worth keeping for that alone |
| `signal-card-v2.html` | 19 Sep 2026 | PROPOSED 19 Sep 2026 · **SUPERSEDED** 20 Sep 2026 by `signal-card-design-a.html` — first pass at applying the decisions. Built a hybrid that was neither a fused stack nor a merged card: internal dividers inside the card padding, sections with no anatomy of their own, and a headline borrowed from the strongest facet and printed twice. The failure is the entry's value — it is why design B needs a location-level elaboration unit before it can exist |
| `signal-card-design-a.html` | 20 Sep 2026 | PROPOSED 20 Sep 2026 · **IMPLEMENTED** 20 Sep 2026 — built in `451a43ca`/`9e9af6fd`/`96323e58`/`08b4bb93`. Still the visual truth for the card: Whole cards, fused by their own borders so the seam runs edge to edge; the marginal-value rule drawn with every cut card shown dimmed and its reason. Spec for `design-signal-card.md` §3 |
| `sentiment-calibration.html` | 20 Sep 2026 | SANDPIT — 27 real cards with the chip blanked, for judging the sentiment label by eye. The instrument behind `label_rule.py`; its 27 judgements are the entire evidence base for §5, and `design-signal-card.md` §5a records that they were made in the wrong volume regime |
| `edit-field-idioms.html` | 20 Sep 2026 | *unreviewed* — inline edit fields, one rule with two treatments and one exemption. Landed with `2593103a` ("an edit field now takes its fill from the ground it sits on") while a concurrent session held this register, so it has a row and not yet a judgement. Whoever owns that change should say which state it is in |
| `signal-card-rules.html` | 20 Sep 2026 | SANDPIT — the review artefact for generation 4: every rule in `design-signal-card.md` shown firing on real cards, so a decision can be judged by its consequence rather than its description. `design-signal-card.md` §0 points at it as **the** thing to open. Built by `experiments/signal_card_options/build_rules.py`; gitignored because the cards carry verbatim participant speech, which is why it needs a row here rather than a commit |
| `signal-card-build-stages.html` | 20 Sep 2026 | SANDPIT — the same corpus drawn once per build tier, so the effect of each tier is visible as a diff rather than asserted. Its first column claimed SHIPPED about generation 3 until `075d7684` corrected it — a mockup that describes the tree can go stale exactly like a doc. Built by `experiments/signal_card_options/build_stages.py`; gitignored for participant speech |
| `signals-rename-surfaces.html` | 20 Sep 2026 | PROPOSED 20 Sep 2026 · **IMPLEMENTED** 21 Sep 2026 — the review sheet for the Analysis→Signals rename: every changed UX surface drawn in the shipped design system with the exact new wording highlighted, and the surfaces that deliberately keep "Analysis" shown beside them split by sense (the run vs the interpretation) so the boundary could be confirmed as one group. Its wording is what shipped. Spec: `design-signals-rename.md` |
| `signals-focus-mode.html` | 21 Sep 2026 | PROPOSED 21 Sep 2026 · IMPLEMENTED 21 Sep 2026 — variant A shipped as drawn; Focus Mode extended to the Signals lens: real card markup over the baked theme, Focus off beside Focus on, the finding's treatment (0.4 wayfinding vs lit) switchable. The candidate CSS is the proposal layer at the bottom of its `<style>`. Spec: `design-focus-mode-signals.md` |
| `signals-heading-hierarchy.html` | 21 Sep 2026 | PROPOSED 21 Sep 2026 · **IMPLEMENTED** 21 Sep 2026 in `b95bf62a` — **the answer was space, not type, and that is the whole point of keeping it.** The location heading and the card headline were byte-identical (`--bn-text-heading` / `--bn-weight-emphasis` / `--bn-colour-text`, measured 17px/490 on both), and eleven mechanisms were drawn over the shipped theme before one was picked. What shipped changed no type token at all. The rejections, so they are not re-proposed: **A** weight 490→420 is real but the faintest of the set (measured 3.63px on SF Pro at 17px, 1.91px on Inter at 18px); **B/F** muting the heading collides with the Codebooks navigator, where `--bn-colour-muted` means *this codebook is switched off*, and both lenses share the panel; **C** breaks the Quotes-lens `<h3>` size parity that `signals.css` states in writing; **D** borrows `h2`'s size without `h2`'s keyline; **E** uppercase was already rejected twice in shipped comments on cross-lens naming grounds; **G** `--bn-weight-starred` (520) is optically the same instance as 490 in SF Pro — measured +1.03px across a 28-character line, so there is no usable step up; **H** 700 is the page-title and destructive-verb weight; **K** the only “move the headline” option that reads needs a sixth weight token (Semibold ~600), which the ladder has no room for. Spec: the commit body |
| `signals-sidebar-indent.html` | 21 Sep 2026 | PROPOSED 21 Sep 2026 · **IMPLEMENTED** 21 Sep 2026 in `b95bf62a` — the follow-on that picked the *value*, once the mechanism above was settled. Five indents over the real navigation (nine locations, thirteen rows, the shipped 280px panel); **each column measures itself on load**, so its costs cannot go stale the way a number in prose does. `--bn-space-md` (12px) shipped. Rejected: **14px**, the Mac app's own `indentationPerLevel` (`ProjectSidebarOutline.swift`, and `CloudImportOutlineView` repeats it) — indistinguishable from 12px in cost and appearance, and two pixels does not buy a sixth spacing token; **24px** (`--bn-space-lg`, the literal mirror of the card's own padding) costs eight of thirteen rows a second line and grows the panel two fifths. Also settles a question that will be asked again: the spacing ladder is **not** an 8px grid — 2.4 / 5.6 / 12 / 24 / 32, rem-round and roughly doubling, with no step between sm and md, and no macOS derivation (it predates the Mac app by five months) |
| `signals-heatmap-sticky-pane.html` | 26 Sep 2026 | *unreviewed* |
| `signals-follow-hide.html` | 30 Oct 2026 | PROPOSED 30 Oct 2026 — how a Signals card follows a researcher's hide: shown set refills from the remaining ranked quotes (shipped cap of 4), the "Show all N" count and the contribution cells derive from what remains, and a parked hidden-quotes control reuses the Quotes lens counter. Real theme CSS and shipped strings; behaviour not built, no owner approval yet. |
| `signals-lens-readiness.html` | 30 Oct 2026 | PROPOSED 30 Oct 2026 — Signals lens grey and unclickable until its first report exists, with "Preparing Signals…" under the project name in the sidebar and no bare page; plan `docs/design-signals-lens-readiness.md`. Real token CSS; the sidebar is native chrome drawn with stand-in glyphs; one new string, owner-written draft. Not built, under review, no owner approval yet. |
| `intensity-graded-circles.html` | 5 Nov 2026 | PROPOSED 2 Nov 2026 · **IMPLEMENTED 5 Nov 2026** — the intensity mark as three growing circles on one centre line; row **G** (radii 3.8 / 4.6 / 5.4, equal pitch) is what ships in `IntensityDots.tsx`; the other rows (steep cone, area-honest, perceptual, no ceiling, single bubble) were measured and not taken, reasons in `design-intensity-mark-research.md` §8 |
| `signal-snapshot-options.html` | 7 Nov 2026 | PROPOSED 7 Nov 2026 — overnight options set for the owner's pick; not approved, nothing built. Durable signal snapshot at HEAD: how drift is recorded, which events write a snapshot, and what a frozen lens shows with no model, with a state timeline of one study; recommends counter + tally, a framework-toggle writer, nothing drawn yet |

## type

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `type-scale-audit.html` | 13 Feb 2026 | PROPOSED 13 Feb 2026 · IMPLEMENTED · SUPERSEDED — drove the v1 type scale; `tokens-typography-v2.css` is the live one |
| `type-scale-comparison.html` | 27 Mar 2026 | PROPOSED 27 Mar 2026 · IMPLEMENTED · SUPERSEDED — drove the v1 type scale; `tokens-typography-v2.css` is the live one |

## website

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `docs-shell-tabs.html` | 19 Nov 2026 | *unreviewed* — added by `cd1190988`; not yet classified against the code |
| `website-bento-welcome.html` | 22 Aug 2026 | IMPLEMENTED — the website bento welcome shipped (separate deploy repo) |
| `website-hero-platform-cta.html` | 27 Aug 2026 | IMPLEMENTED — the website hero CTA shipped |
| `highlighter-playground.html` | 25 Sep 2026 | *unreviewed* |
| `windows-install-cta.html` | 19 Nov 2026 | *unreviewed* — added by `c7859c8e4`; not yet classified against the code |

## welcome

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `webview-context-menu-proposal.html` | 15 Oct 2026 | *unreviewed* — added by `fd0c9a31`; registered at the 0.38.0 release so the gate holds, not yet classified against the code |
| `welcome-carousel-playground.html` | 15 Jul 2026 | SANDPIT — carousel instrument from the same series; `welcome-fibonacci-rotating.html` is canonical |
| `welcome-dismiss-options.html` | 3 Oct 2026 | *unreviewed* — added by the welcome model 2 session (ways to switch off the macOS welcome pane). Not classified by its owner |
| `welcome-fibonacci-composed.html` | 15 Jul 2026 | PROPOSED 15 Jul 2026 · SUPERSEDED by `welcome-fibonacci-rotating.html` (canonical) |
| `welcome-fibonacci-refine.html` | 15 Jul 2026 | PROPOSED 15 Jul 2026 · SUPERSEDED by `welcome-fibonacci-rotating.html` (canonical) |
| `welcome-fibonacci-rotating.html` | 15 Jul 2026 | IMPLEMENTED — the **canonical** fibonacci welcome; the others in the series are its drafts |
| `welcome-fibonacci-variants.html` | 15 Jul 2026 | PROPOSED 15 Jul 2026 · SUPERSEDED by `welcome-fibonacci-rotating.html` (canonical) |
| `welcome-gradient-playground.html` | 19 Aug 2026 | SANDPIT — gradient tuner for the welcome surface |
| `welcome-layout-experiments.html` | 15 Jul 2026 | PROPOSED 15 Jul 2026 · SUPERSEDED by `welcome-fibonacci-rotating.html` (canonical) |
| `welcome-science-animations.html` | 25 Jul 2026 | IMPLEMENTED — “**reference spec**” for `WelcomeIllustrations.swift`, and the website welcome cells were ported from it |
| `welcome-science-disclosure.html` | 19 Jul 2026 | SANDPIT — disclosure variants for the science welcome cell; the cell itself ships (`welcome-science-animations.html`) |
| `welcome-separate-window.html` | 3 Oct 2026 | *unreviewed* — added by the welcome model 2 session (welcome in its own window). Not classified by its owner |
| `welcome-studytools-animations.html` | 20 Aug 2026 | IMPLEMENTED — cited from `WelcomeHomeView.swift`’s own doc comment |
| `welcome-focus-cell-build.html` | 22 Sep 2026 | *unreviewed* |
| `welcome-focus-cell.html` | 22 Sep 2026 | *unreviewed* |
| `welcome-tapestry-cell.html` | 11 Oct 2026 | IMPLEMENTED 9 Oct 2026 — the Session timeline slot in Study tools. Storyboard D (top) is generated from the shipped Swift template by `scripts/gen-welcome-timeline.py --mockup`; candidates A–C below it are the drafts it was assembled from |

## window

| Mockup | Last edit | Lifecycle |
|---|---|---|
| `window-master-child-states.html` | 19 Aug 2026 | IMPLEMENTED — master/child window states ship |
| `window-menu-naming.html` | 19 Aug 2026 | IMPLEMENTED — the Window menu naming shipped |
