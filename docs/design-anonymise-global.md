---
status: proposed (owner rulings 9 Dec 2026; nothing built)
last-trued: 2026-12-09
trued-against: HEAD of claude/gracious-fermi-6ou94j on 2026-12-09 (after 9cc07ab)
---

# Anonymise: one global preference

_Proposed 9 Dec 2026, from an audit of every place the Anonymise switch is read or
ignored. The audit's raw findings are not reproduced here; the conclusions that
changed the design are._

## The rulings (owner, 9 Dec 2026)

1. **One preference, global, sticky, default off.** It replaces the per-export flag
   *and* the agent switch (`projects.mcp_anonymise` / `BRISTLENOSE_MCP_ANONYMISE`).
   Turning it on in one place is on everywhere, immediately.
2. **The toggle lives in the export pulldown** (web dropdown and the Mac export
   popover), where the researcher is choosing what to send, and in general Settings.
   It does **not** live in a save panel, a File-menu item or the Export Report modal.
   The preference has the exporter's back.
3. **Quiet reassurance, not more options.** Every surface that sends participant
   data out shows one read-only line saying where the preference stands (§ The line).
4. **The HTML export keeps all its extra scrubbing** (source filenames, roles, word
   timings, the discussion guide's never-asked lines). It is triggered by the same
   preference as the names. There is no second, deeper mode.
5. **Copy to clipboard inherits the preference**, with no argument to forget.
6. **Miro and FigJam stay codes-only and are not touched.** Names as an option,
   consistent with the rest, is a later item (§ Deferred). No scope added here.

## Why the current shape has to go

Today the switch is a per-call boolean, so each call site decides:

| Site | What it does |
|---|---|
| Mac export popover | Has a toggle, but `@State`: it resets every time |
| Web export dropdown | No toggle; Copy, Spreadsheet and Clips always pass `false` |
| Card menu Copy Quote | Hardcodes `false`: copies a participant's name after Anonymise is on |
| Legacy Copy as CSV (Mac Quotes menu) | Has no anonymise parameter at all; always names |
| Save-panel checkbox and Export Report modal | Carry the toggle where it is least seen, and need a re-fetch of an alternate URL (`WebView.swift`, R74) because the panel can flip the flag after the request was built |

The server is already correct everywhere it is asked (`extract_quotes_for_export`,
`_anonymise_data`, `build_clip_filename`, `resolve_speaker_names`). The defects are
all in who gets asked, which is what a stored preference removes.

## The preference

- **Resolution.** The server reads the stored preference when an export starts.
  `anonymise` on export routes becomes an optional override (`None` = use the
  preference), kept for scripts and tests. Clients stop passing it.
- **Storage, CLI and web.** The instance DB (`~/.config/bristlenose/bristlenose.db`),
  where `server/CLAUDE.md` already reserves cross-project settings. Not a
  project-scoped table: the preference is not per study.
- **Storage, Mac.** `UserDefaults` is the global store. A Mac runs one sidecar per
  study (`ServeFleet`), so the value is **pushed to every running serve over the API
  when it changes**, and each serve reads the current value when it starts. The env
  var and restart that carry it today (`BRISTLENOSE_MCP_ANONYMISE`, applied on a
  prefs-changed restart, hence `ServeEnvStaleness`) are the wrong transport for a
  switch toggled mid-export. The exact push path is the one open design item.
- **Agents.** `_mcp_anonymise_active` reads the same preference. A consequence to
  confirm: unticking Anonymise in an export also changes what a connected agent
  sees. That is the point of one switch.
- **Client.** The SPA loads the preference at start into a store with `subscribe`.
  The clipboard path builds its text synchronously from that store, on purpose (a
  fetch inside a copy would leave the user-gesture stack and break Safari).
- **Offline HTML.** A snapshot: it embeds the value it was exported with.

## Toggle surfaces

Export pulldown (web and Mac popover), Settings ▸ General (new row), Settings ▸ MCP
Agents (the existing toggle, now this one). Nothing else carries a control.

## The line

One read-only line, the same words on every surface that sends participant data
out: **"Participant names removed"** / **"Participant names included"**.

- Both states, equally quiet: no colour, no icon, no warning style. "Participant"
  is deliberate; moderators and observers stay named.
- One key pair, 21 locales. A helper on each side (SPA, Swift `AnonymiseStatus`);
  surfaces call it and never write their own sentence.

| Surface | Where the line goes |
|---|---|
| HTML report, quotes CSV / XLSX | The save panel's `message` |
| Copy Quotes, card Copy Quote | A suffix on the "N quotes copied" toast |
| Clips | The start toast or activity chip |
| Web Export Report modal | A footnote (replaces the checkbox) |

**Exempt, with reasons, and pinned by the test below:** the export pulldown and
Settings (the toggle is the state); Miro and FigJam (codes only, deferred); the chat
lens (codes only); MCP (`names_withheld` already tells the agent); Reveal
Transcripts, diagnostics copy and path copy (files and paths, not exports of
quotes); Screens export and Copy Screens (participants' screen content, which a
name switch does not cover. Worth one sentence in the user docs).

## Removals

Save-panel `ExportAccessoryView` and the alternate-URL re-fetch in `WebView.swift`;
the `ExportDialog` checkbox and `initialAnonymise` plumbing in `AppLayout.tsx`; the
legacy `copyAsCSV` menu item and bridge case; gallery entry M03 (reworded: no
checkbox to tick); the `anonymise` payload on bridge actions; the `PUT
/agent-settings` route's per-project write (nothing on the Mac reads it today).

## Tests

- **Register test, in the shape of `tests/test_serve_export_coverage.py`:** every
  route and bridge action that can emit participant names is classified "uses the
  resolved preference" or "exempt, with a reason". A new export fails the build
  until someone decides.
- Mutation-check each fix alone (CLAUDE.md § tests): the clipboard, card Copy Quote
  and CSV paths were the three that leaked.
- The existing anonymise suites keep passing with the preference in place of the
  parameter (`test_export_anonymise_buckets`, `test_trust_export_absence`,
  `test_serve_quotes_export`, `test_serve_clips_export`, `test_trust_mcp_name_map`).

## Existing rulings this collides with (settle before building)

The docs and mockups were swept on 9 Dec 2026. Six standing statements disagree with
the rulings above. Each needs an explicit decision, not a quiet overwrite.

1. **"Deliberately not persisted."** `design-display-preferences.md:79`: the popover
   is recreated each open "so a researcher never ships an unexpectedly anonymised
   export". Ruling 1 reverses it. Mitigation: the pulldown toggle shows state, and
   every export surface carries the line.
2. **"Anonymise is a checkbox on the export save panel."**
   `design-desktop-menu-actions.md:47` (28 Jul 2026: "one command, one dialog"), and
   `WebView.swift` / `ExportAccessoryView`. Ruling 2 reverses it.
3. **The label. Settled (owner, 13 Dec 2026): one pair of strings on every surface,
   the Mac popover's own.** Switch title **"Anonymise"**, hint **"Remove participant
   names"** (`desktop.menu.quotes.anonymise` / `anonymiseHint`, unchanged). The web
   dropdown's new switch reads those strings, not new ones; the owner rejected a longer
   web hint ("Strips names from metadata, filenames, and speaker labels...") as too
   long and as a needless deviation from the Mac. Earlier steps, superseded: on
   10 Dec the owner edited the Export Report modal's pair to "Remove participant names"
   and a shorter hint; that modal checkbox goes away under ruling 2, so it needs no
   new wording. "Hide names" (`agent-scope-v1.html:353`) is dropped. The Mac welcome
   tip (`desktop.welcome.home.tips.shareReport`) is reworded to "Share a
   self-contained HTML file." / "Opens in any browser. Anonymise option removes
   participant names." with the "Share a report" link unchanged, consistent with the
   title. The line ("Participant names removed/included") is unchanged.
   Background: `design-export-html.md:198` renamed the old web label because
   "Anonymise" overpromises (a procurement blocker); that risk returns on the web, and
   the hint beside the title is what carries the honest claim. The caveat that names
   spoken inside quotes are not removed no longer sits in the switch text; it lives in
   the user docs (owner, 13 Dec 2026: "the user docs is enough today"; the website
   repo's `docs-src/`, owed there, not here). All 14 variants:
   `docs/mockups/anonymise-label-variants.html`.
   **Owed:** a new dropdown switch that reads the two Mac keys through a shared web
   key pair (new `common` keys with the same English, 21 locales,
   `check-locales.py --strict`); the Export Report modal's two keys retire with the
   checkbox. `names_withheld` stays as the wire field; `redactPii.link` ("Strip
   names and more") must not borrow these words (item 4).
4. **Redaction stays out of the export surfaces.** `design-redact-pii.md:1431`: "they
   just have anonymisation — don't mix up the 2." The line is about names only and
   must never mention redaction, even on a `pii_redacted` project.
5. **Per-project vs global.** `design-multi-project.md:565` says the cross-project
   People tab "must respect per-project anonymisation settings". Global replaces
   "per-project": the same preference governs that tab when it exists.
6. **Two owners of one rule.** `design-notebook.md` N9/§11 proposes a server-side
   `anonymise.py` ("one name rule, not five") and a free-text name check. This doc
   owns the **preference and its surfaces**; the notebook doc keeps the free-text
   name check. `anonymise.py` is the one place the preference is *applied*, so build
   it once, here, and have the notebook call it.

## Register of docs, mockups and strings

Every file that mentions the switch, by what to do with it once this is agreed.
Counts are of lines naming it. Not listed: files that name `presidio-anonymizer`.

**A. Contradicts a ruling: rewrite.**
`design-display-preferences.md`; `design-desktop-menu-actions.md` (§`exportAnonymised`,
rows 47 and 400); `design-export-html.md` (the checkbox, the label note, the matrix);
`design-html-report.md` §Quote attribution (229–236: "default `false` at every layer",
the dropped clipboard column); `design-export-sharing.md:184`;
`design-export-transcripts.md` (70–81, the query flag and checkbox);
`design-export-clips.md` (168: a `--anonymise` flag that does not exist in the CLI);
`design-desktop-settings.md:191–193` (the env-var fan-out via
`ServeFleet.applyEnvChange` is the transport this replaces); `design-multi-project.md`;
`design-agent-reference-format.md` §7 and open question 7 (which Anonymise governs the
panel: **answered**, there is one); `design-notebook.md` (N9; 523–524, 542, 550, 698)
and `design-printing.md:22` (names print whatever Anonymise says; post-v1).
Mockups: `export-menu-comparison.html:131` ("remains the checkbox inside the Export
Report modal"), `form-layout-four-fixes` and `form-layout-v2` (`.gen.py` and `.html`:
they draw the modal checkbox row), `notebook-lens.html` (the per-preview tick starts
from the popover's switch, `.gen.py:2567`), `mcp-extension-ux.html` (278 says per-project,
291 says that is wrong), `people-lens-scopes.html:954,1365` (the shipped checkbox).

**B. Restates the policy: replace with a pointer to this doc.**
`SECURITY.md` § Anonymisation boundary; `README.md` feature bullets (60, 1860);
`bristlenose/data/bristlenose.1:140`; `glossary.md` rows 62–64 and 68;
`design-decisions.md` § Anonymisation boundary; `design-people.md` (J13, 1151, 1255);
`design-chat-lens.md:538`; `design-agent-standing-orders.md` (220, 487, 530, 552, 560:
its "never" list names `PUT /agent-settings`); `design-mcp-session-roster.md:72`;
`design-mcp-extension.md:45`; `design-mcp-server.md` (152, 895–899);
`how-to/INDEX-proposal.md` (106, 163); `testing/coverage-inventory.md` (108–118);
`bristlenose/server/gotchas.md`; `.claude/agents/security-review.md` (110, 212, 334,
423) and `user-documentation-review.md:64`; `CLAUDE.md` (HTML report features);
`.claude/reference-docs.md:31` (add this doc to the export group).
Mockups already drawn to the intended design, kept as references:
`export-popover-lenses.html` (the fixed-frame pulldown with the global switch),
`mcp-agents-pane.html`, `mcp-native-proxy-decisions.html`,
`mcp-spike-ux-walkthrough.html`, `agent-scope-v1.html`.

**C. Strings: the policy as shipped text.**
`common.export.anonymise` / `anonymiseHint`; `desktop.menu.quotes.anonymise` /
`anonymiseHint`; `desktop.json:743` ("anonymise first if you like");
`desktop.json:916` (the Agent Access disclosure: "unless you enable Anonymise");
four entries in `en-value-pins.json`; `glossary.csv`; `design-i18n.md:630`;
translator decisions in `i18n-reviews/` (de, es, fr, ja, pt-BR, pt-PT) and
`i18n-glossary-proposals.md`. The label decision (3 above) moves all of these at once:
a 21-locale change (`check-locales.py --strict`).
Not in this repo and owed: the website's `docs-src` pages on exporting, and the
connect-an-agent page.

**D. Historical: do not edit.**
`CHANGELOG.md`, the README release history, `release-log.md`, `todo-archive.md`,
`status-history.md`, `TODO.md`, `docs/archive/**` (including
`archive/mockups/miro-native-flow.html`), `experiments/**`, `talks/`, `research/`.

**E. A different feature: leave alone.**
PII redaction and the Presidio packages (`pyproject.toml`, `rpm/`, `packaging/`, the
sidecar spec, `design-redact-pii`, `design-modularity`, `design-python-floor`,
dependency docs), feedback text scrubbing (`design-feedback-native`), consent levels
(`consent-gradient`).

**Not read.** About 25 files with one mention each (for example `design-screens*`,
`design-project-*`, `design-progress-layer`, `design-focus-mode`, most of the smaller
mockups) were classified by their grep line only, and I did not read them in full.

## Assumptions to confirm (smallest scope taken)

- **Exports only.** The preference governs what leaves the app, not the live report
  on screen. Extending it to the Quotes lens and sessions grid is a separate piece
  of work.
- **Clipboard keeps the name column, blank, when anonymised.** Today the column is
  dropped, which shifts the timecode from column 4 to 3 in a paste target. The
  spreadsheet export already blanks rather than drops.
- **Default off**, as `SECURITY.md` states.

## Deferred

**Names as an option on Miro and FigJam boards**, consistent with the rest. Not a
priority; boards are codes-only today and `SECURITY.md` promises it, so doing this
changes a promise as well as code. One-line backlog entry for `100days.md`:

> Miro / FigJam boards: optional participant names, following the global Anonymise
> preference. Boards are codes-only today (SECURITY.md); reverse the promise
> deliberately, then add the line. See design-anonymise-global.md.
