---
status: working catalogue, proposed 12 Dec 2026, revised 22 Dec for agenda 3 (Part 0: every docs page that describes UI gets an image; supersedes the 'many pages need none' counts below); nothing built; drafted overnight by three research agents reading the docs pages and the UI strings, merged by hand. Treat every row as a proposal to react to.
last-trued: 2026-12-22
trued-against: bristlenose-website docs-src/*.md (all 40 pages, 22 Dec 2026), content/index.html (12 Dec), bristlenose/locales/en/*, design-screenshots.md (22 Dec agenda 3), desktop/Bristlenose/Bristlenose/ScreenshotScene.swift (22 Dec)
---

# Screenshot catalogue: the homepage and every docs page

What each homepage row, carousel and docs page needs, defined from the text it illustrates. The pipeline that produces them is `design-screenshots.md`; the store set is the small part and is not covered here.

## Counts

- **Homepage:** 12 rows, 7 of them carousels, about 20 images today (all on the old IKEA data, no alt text).
- **Docs, 40 pages (revised 22 Dec, see Part 0: 37 describe UI and all get an image; 53 firm shots, 43 pairs plus 10 text blocks):** the original 12 Dec count was **39 firm image shots** across the three groups below (group A 11, group B 14, group C 14), plus 4 conditional or deferred (1 in B, 3 in C), each a light and dark pair. Many pages need none: words suffice, or they reuse another page's shot by id.
- **Terminal transcripts:** six, to publish as copyable text blocks, not images.
- **Native vs web:** roughly 2 in 3 of the docs shots are native Mac window or sheet states; the rest are web report content a Playwright driver can reach.

## What the three groups agree on

1. ~~**Most pages deserve few shots.**~~ **Superseded 22 Dec by agenda 3 (Part 0):** a page that describes UI always shows it at least once; the D1 ladder now decides *which* image and whether it is a reuse, not whether there is one. The 12 Dec text was: the D1 ladder holds: of 40 pages, several need none (configuration, cloud-or-local, tag-for-meaning, codebook-frameworks, how-it-works, academic-sources, research-foundations, languages, redact-pii, set-up-other-providers).
2. **The five provider pages share one set** of Bristlenose-side shots (the LLM Provider pane, the out-of-credit notice), owned by set-up-claude and reused by id on the ChatGPT and Gemini pages. Everything on the provider's own site, billing and spend limits stays words.
3. **Terminal output is text**, captured once from the frozen run and pasted in, not photographed.

## Hard states, and what produces them

| State | Needs |
|---|---|
| Native settings panes with example data (Azure, key fields, Ollama chooser) | Scene seeds: a provider status overlay forcing "Online" with a masked placeholder key (model: `AzureSettingsFixture`), a pinned RAM figure, the out-of-credit pill settable from a scene |
| Mid-run sidebar row, hovered; cloud-import window states; Teams sign-in failure | Frozen fixture states; `FixtureCloudSource` variants |
| Antenna solid vs pale, MCP Agents pane | Two extra empty sidebar projects; a faked "Claude Desktop installed" probe |
| Re-analyse sheet, first-run AI Analysis sheet | Native sheets; the second has a seed already |
| AutoCode review modal | A frozen AutoCode run: **one paid LLM call**, taken once at the study freeze |
| Word-by-word highlight in the player | Word timings, which a VTT-origin study lacks; needs a transcribed session |
| Signal cards with a flag | Enough sessions and sentiment spread; three may not be enough |
| Miro connected state | A stubbed `GET miro/status` route in the driver |
| Terminal transcripts | One real LLM run; `bristlenose doctor` in a clean config with a fake key |
| A second window (P3) | Multi-window scene support; dropped unless wanted |

## What the frozen Opholdsstue study must contain

From group C's list, widened by A and B: an observer session (`o1`); display names for p1 to p3 (not from the real source study; covered by the deny-list); synthetic video and thumbnails for all three sessions; at least one manual tag, Norman's codebook installed with AutoCode frozen in and a partial review, a second framework installed then switched off; at least two starred quotes and one hidden quote; sentiment spread enough for one signal card to carry a flag (add a session before editing output); a transcribed session with word timings for the player shot.

## Where the docs disagree with the product (fix with the shots, not shot-dependent)

- **"LLM tab"** on four provider pages: the tab is **LLM Provider**.
- **Appearance:** the page lists 2 palettes; the Mac picker offers 8.
- **Azure:** the "key not verified" warning is true only for the CLI; the Mac app validates.
- **Ollama troubleshooting** quotes CLI error text, not what the Mac pane shows. The default models on the ChatGPT and Gemini pages may not match the Mac app's.
- **Welcome window:** `welcome.subtitle` says "nothing uploaded", which contradicts the product stance that the analysis is an outbound LLM call. **Do not photograph Welcome until it is changed.**
- **Teams admin page** never mentions the Copy Link for IT button.
- **run-an-analysis** uses "7 of 8" where the shot will say "2 of 3"; `bristlenose pipeline` symbols are unexplained.
- **use-codebooks:** "Browse Library" is **Browse Codebooks**; the example still names Ikea; the left panel groups are Default auto-tags, Manual tags, Frameworks.
- **send-to-miro:** "Colour stickies by" is **Sticky colours:**.
- **export-quotes and export-clips:** the All / Selected / Starred scope rows and the burn-subtitles option are undocumented.
- **miro-app:** `miro-app-panel.png` is stale (the panel now has the fish heading and a different paste area).
- **read-transcripts:** the transcript timeline and gutter exist in code and the page does not mention them; check their flags before freezing a scene.
- **Homepage:** H8 (clips) shows the spreadsheet row's picture; `spreadsheet-menu.png` is used twice; no image has alt text.

---

## Part 0. Agenda 3: every page that describes UI shows it (22 Dec 2026)

**Owner's rule (22 Dec):** browsing the docs should feel like using the app. A reader mid-task should recognise they are in the right place and have a picture of what they are about to do, so the picture sets expectations that words cannot. **Every docs page that talks about a piece of UI carries at least one image**, a light and dark pair, cropped by element (selector plus padding), native chrome only where the native part is the subject. English first.

**This overrides every "No screenshot: words suffice" verdict, and the "many pages need none" count, in Part 2 below.** The old per-shot reasoning (state, crop, why) in Part 2 still stands for the shots it defines; what changed is which pages get a picture at all. A page with no UI says so in one line. The machine-readable twin of this part is `docs/private/screenshots-spike/docs/shots.docs.yaml` (private, gitignored); the tables here are generated from it.

### Verdict

- **40 docs pages; 37 describe UI and get at least one image.** Exempt, one line each: `academic-sources` (a bibliography), `research-foundations` (provenance prose), `cloud-or-local` (a decision page: the only UI it touches is the choice the setup pages show; it may cite `set-up-claude-llm-pane` for free, an owner call).
- **Six pages have no Mac window to photograph** (`cli`, `set-up-other-providers`, `redact-pii`, `supported-files`, `output-files`, `the-pipeline`). Their hero is a **terminal transcript published as a text block**, which the site can style as a terminal panel. That is an owner ruling (O4 below): if a text block does not count as 'an image', these six pages need rendered terminal images in both themes and the terminal engine changes.
- **53 firm shots (43 light/dark pairs = 86 image files, 10 text blocks), 34 of them heroes**; 5 deferred and 1 conditional on top. Earlier catalogue: 39 firm. The growth is the pages it had ruled 'no shot' (`languages`, `how-it-works`, `tag-for-meaning`, `codebook-frameworks`, `configuration`, `cli`, `supported-files`, `output-files`, `redact-pii`, `set-up-other-providers`, `windows`, `privacy`, `the-pipeline`) now getting a hero, most by **reusing an id**, not a new capture.
- **Hero status across 37 pages:** 12 ready (capturable with the hook and driver as built, once the study is frozen and the web driver exists), 18 need a new scene-hook capability or terminal capture, 5 wait on study content, 2 are free reuse.
- **Per release this is 86 images to re-shoot and pixel-diff** (plus 10 text blocks to re-run), on top of the store set and the home rows; the manifest status field is what the contact sheet reads.

### Summary: every page

Hero = the one image a reader must get. 'Scene needs' are the scene-hook capabilities (H*) the hero lacks; 'Blocked on' is everything else (W web driver, T terminal engine, F study content, O owner or text fix). Status: `ready` = capturable on today's hook and the planned web driver; `reuse` = no new capture.

| Page | UI? | Hero shot id | Engine | Scene needs | Blocked on | Hero status |
|---|---|---|---|---|---|---|
| academic-sources | no | none (exempt) | — | — | — | exempt |
| research-foundations | no | none (exempt) | — | — | — | exempt |
| cloud-or-local | no | none (exempt) | — | — | — | exempt |
| install | yes | `install-settings-transcription` | native | — | — | ready |
| welcome | yes | `welcome-feedback-modal` | web | — | W2 | ready |
| first-analysis | yes | `first-analysis-quotes-page` | web | — | F7 | ready |
| run-an-analysis | yes | `run-an-analysis-sidebar-progress` | native | H3 | O3 | needs-hook |
| windows | yes | `windows-file-menu` | menu | H10 | — | needs-hook |
| cli | yes | `cli-help` | terminal (text) | — | T1, O4 | needs-hook |
| configuration | yes | `set-up-claude-llm-pane` | native | H1 | O3 | needs-hook |
| supported-files | yes | `supported-files-folder-tree` | terminal (text) | — | T1, O4 | needs-hook |
| output-files | yes | `output-files-tree` | terminal (text) | — | T1, O4 | needs-hook |
| the-pipeline | yes | `the-pipeline-cli-progress` | terminal (text) | — | T1, O4 | reuse |
| import-recordings | yes | `import-recordings-list` | native | H2 | — | needs-hook |
| recording-permissions | yes | `recording-permissions-status-column` | native | H2 | — | needs-hook |
| teams-admin-approval | yes | `teams-admin-approval-copy-link` | native | H2 | O3 | needs-hook |
| set-up-claude | yes | `set-up-claude-llm-pane` | native | H1 | O3 | needs-hook |
| set-up-chatgpt | yes | `set-up-claude-llm-pane` | native | H1 | O3 | needs-hook |
| set-up-gemini | yes | `set-up-claude-llm-pane` | native | H1 | O3 | needs-hook |
| set-up-azure | yes | `set-up-azure-pane` | native | H1 | O3 | needs-hook |
| set-up-ollama | yes | `set-up-ollama-model-chooser` | native | H7 | — | needs-hook |
| set-up-other-providers | yes | `set-up-other-providers-configure` | terminal (text) | — | T1, O4 | needs-hook |
| connect-an-agent | yes | `connect-an-agent-mcp-settings` | native | H8 | — | needs-hook |
| anonymous-analytics | yes | `anonymous-analytics-settings-general` | native | — | — | ready |
| privacy | yes | `anonymous-analytics-first-run-disclosure` | native | H5 | — | needs-hook |
| languages | yes | `languages-settings-pane` | native | — | O1 | ready |
| appearance | yes | `appearance-palette-edo` | web | — | W2 | ready |
| keyboard-shortcuts | yes | `keyboard-shortcuts-focus-selection` | web | — | W2 | ready |
| redact-pii | yes | `redact-pii-summary` | terminal (text) | — | T1, O4 | needs-hook |
| read-transcripts | yes | `read-transcripts-transcript` | web | — | W2, F3 | needs-freeze |
| how-it-works | yes | `how-it-works-quotes-overview` | web | — | — | ready |
| tag-for-meaning | yes | `use-codebooks-tag-picker` | web | — | W2, F2 | needs-freeze |
| use-codebooks | yes | `use-codebooks-left-panel` | web | — | F2 | needs-freeze |
| codebook-frameworks | yes | `use-codebooks-browse` | web | — | F2, O3 | needs-freeze |
| signals | yes | `signals-cards` | web | — | F5 | needs-freeze |
| share-report | yes | `share-report-export-dialog` | web | — | W2 | ready |
| export-quotes | yes | `export-quotes-menu-web` | web | — | W2, F7 | ready |
| export-clips | yes | `export-clips-menu-web` | reuse | — | W2, F7 | reuse |
| send-to-miro | yes | `send-to-miro-board-form-web` | web | — | W3, O3 | ready |
| miro-app | yes | `miro-app-export-tab` | web | — | — | ready |

### What the reader should see on arrival (hero, per page)

The 'you should see this' moment for each hero. State, crop selector and pair live in the manifest; the detailed rationale for shots that existed before agenda 3 is in Part 2 under the shot's id.

- **install** (`install-settings-transcription`): the Transcription pane as the reader meets it: the Whisper row with its Download Now button, so 'nothing happens until I press it' is understood before they press it.
- **welcome** (`welcome-feedback-modal`): the five faces with Good chosen, the empty message box and the anonymous note: they know what 'pick a face, write a line, send' looks like before they click.
- **first-analysis** (`first-analysis-quotes-page`): the Quotes page: a section heading and three quote cards from p1, p2, p3, one starred; 'this is what I get at the end'.
- **run-an-analysis** (`run-an-analysis-sidebar-progress`): the sidebar row mid-run with its ring and 'Transcribing · 2 of 3 · ~1 min left', stop cross showing on hover.
- **windows** (`windows-file-menu`): the File menu open on New Window ⌘⌥N; the reader sees the menu item they are about to use.
- **cli** (`cli-help`): the command list that `bristlenose --help` prints, as the reader will see it in their own terminal.
- **configuration** (`set-up-claude-llm-pane`): the Mac Settings pane the page's info box points at (Claude selected, Online); the CLI part below is text.
- **supported-files** (`supported-files-folder-tree`): a three-line tree: p1.mp4 and p1.vtt are one session, p2.m4a another, p3.docx a third.
- **output-files** (`output-files-tree`): the real bristlenose-output tree two levels deep, the hidden .bristlenose folder visible.
- **the-pipeline** (`the-pipeline-cli-progress`): the progress a run prints, stage lines with checkmarks and the est. cost line.
- **import-recordings** (`import-recordings-list`): the whole import window: Window and Filter at the top, seven columns, footer arithmetic, Import 3 Recordings enabled.
- **recording-permissions** (`recording-permissions-status-column`): one list holding every 'can't fetch' state: an organiser's name where the checkbox would be, Needs access, Unavailable, Not recorded, and a normal row.
- **teams-admin-approval** (`teams-admin-approval-copy-link`): 'Sign-in didn't finish' with Try Again and Copy Link for IT; the researcher's half of the page, in the app's own words.
- **set-up-claude** (`set-up-claude-llm-pane`): Settings ▸ LLM Provider, Claude selected and Online, key masked; 'this is where the key goes and what success looks like'.
- **set-up-chatgpt** (`set-up-claude-llm-pane`): the same pane, captioned 'shown with Claude; the pane is the same for each provider'.
- **set-up-gemini** (`set-up-claude-llm-pane`): the same pane, captioned as above.
- **set-up-azure** (`set-up-azure-pane`): the Azure pane with Endpoint, Deployment name and API version in the page's own example values.
- **set-up-ollama** (`set-up-ollama-model-chooser`): the on-device model chooser with the recommended row marked and a too-big model dimmed, tuned to 32 GB.
- **set-up-other-providers** (`set-up-other-providers-configure`): the configure prompt with hidden key entry, the 'Analysis: mistral:… via any-llm' first line and a doctor result, as copyable text.
- **connect-an-agent** (`connect-an-agent-mcp-settings`): Settings ▸ MCP Agents: the Agent picker on Claude Desktop, one switch for Anonymise, Opholdsstue in the table, Install Plugin ready.
- **anonymous-analytics** (`anonymous-analytics-settings-general`): the two Settings rows, news on and analytics off, with the wording the user will read at the switch.
- **privacy** (`anonymous-analytics-first-run-disclosure`): the first-run AI Analysis sheet, the app's own Sent and Never sent lists.
- **languages** (`languages-settings-pane`): the Language row in Settings ▸ Appearance with its 'report content is not translated' legend.
- **appearance** (`appearance-palette-edo`): the same three quote cards in the Edo palette, light and dark; the default palette and Focus Mode off/on beside it.
- **keyboard-shortcuts** (`keyboard-shortcuts-focus-selection`): four cards in two columns, one with the cursor, two selected, one starred: three looks the tables name but never show.
- **redact-pii** (`redact-pii-summary`): a pii_summary excerpt (Timecode, Type, Original, Replaced with, Score) with fictional values, as text.
- **read-transcripts** (`read-transcripts-transcript`): a transcript with its sticky header, journey chain, muted moderator turn, knocked-back context and a margin annotation.
- **how-it-works** (`how-it-works-quotes-overview`): the Quotes lens grouped into sections and themes: the structures the page names, in one picture.
- **tag-for-meaning** (`use-codebooks-tag-picker`): the tag picker open on a quote with coloured group headers; where the method turns into a keypress.
- **use-codebooks** (`use-codebooks-left-panel`): the Codebooks lens: Default auto-tags, Manual tags, Frameworks, Norman on with a pending count, a second framework off.
- **codebook-frameworks** (`use-codebooks-browse`): the Codebook Library cards: title, author, size, one installed, one not.
- **signals** (`signals-cards`): two signal cards with chips, three metrics, voices count and evidence, one carrying a flag.
- **share-report** (`share-report-export-dialog`): the Export report dialog with 'Remove participant names from labels' unchecked and its hint.
- **export-quotes** (`export-quotes-menu-web`): the Export menu open: Copy Quotes, Save as Spreadsheet, Extract Video Clips…, with All / Selected / Starred counts.
- **export-clips** (`export-clips-menu-web`): the Extract Video Clips group alone: burn-subtitles checkbox and the three scope rows.
- **send-to-miro** (`send-to-miro-board-form-web`): the connected board form: account and team named, Board name, Sticky colours, Create board.
- **miro-app** (`miro-app-export-tab`): the Miro app tab stack: Once / either / or / then.

### New shots agenda 3 adds (not in Part 2)

| id | Page | State | Crop | Engine | Cost |
|---|---|---|---|---|---|
| `windows-file-menu` | windows | File menu open on New Window (⌘⌥N), and as a second crop the sidebar context menu on Open in New Window | menu bar region, tight on the open menu | menu | H10: a menu cannot be shot by window id; region capture on the host preflight Space |
| `languages-settings-pane` | languages | Settings ▸ Appearance, Language row only (picker closed) | the Language row plus its legend, pad 12 | native | none: `settings:appearance` exists; crop to the row so the 8-vs-2 palette question is not in frame |
| `appearance-settings-pane` | appearance | Settings ▸ Appearance whole pane | pane | native | owner: the picker lists eight palettes, the page two (O1) |
| `how-it-works-quotes-overview` | how-it-works | Quotes lens grouped by theme: the same capture as store frame 1 | the Quotes lens content, no chrome | web | free once store frame 1's scene exists |
| `cli-help` | cli | `bristlenose --help` | the whole listing | terminal | T1; no key, no LLM |
| `redact-pii-summary` | redact-pii | `pii_summary.txt` excerpt from a `--redact-pii` pass over a synthetic transcript | the file's layout, five rows | terminal | T1; local Presidio only; values from a synthetic transcript, never a real run |
| `set-up-other-providers-configure` | set-up-other-providers | `bristlenose configure any-llm`, hidden key, first run line, doctor | the whole exchange | terminal | T1; fake key; check configure does not validate against the network |

### Reuse by id (one capture, several pages)

- `set-up-claude-llm-pane` serves **set-up-claude, set-up-chatgpt, set-up-gemini, configuration** (and optionally cloud-or-local), captioned 'shown with Claude'. `set-up-claude-out-of-credit-notice` serves the first three.
- `anonymous-analytics-first-run-disclosure` serves **anonymous-analytics** and **privacy**.
- `export-quotes-menu-web` serves **export-quotes**, and `export-clips-menu-web` is a crop of the same scene. `export-quotes-popover-mac` serves **export-quotes, share-report, how-it-works** (the Anonymise switch).
- `use-codebooks-tag-picker` serves **use-codebooks** and **tag-for-meaning**; `use-codebooks-browse` serves **use-codebooks** and **codebook-frameworks**.
- `first-analysis-cli-run` is also **the-pipeline-cli-progress** (one transcript). `run-an-analysis-sidebar-progress` is also cited by the-pipeline.

### New scene-hook capabilities needed, ranked

Read from `ScreenshotScene.swift` on 22 Dec: it has `open` (`settings:<pane>`, `import:<platform>:<scenario>`, `player`), `llmStatuses`, `openSize`, `playerTimecode`, `lens`, `place`, appearance, window. Ranked by how many pages need the capability for any shot, then by how many for the hero. Deferred shots do not count.

| Rank | Capability | Pages (any shot) | Pages (hero) | What |
|---|---|---|---|---|
| 1 | **H10 open-popover-or-menu** | 9 | 1 | open: a named toolbar popover (export, switchSession) or app menu (File, Help) or sidebar context menu, with optional web pre-steps (press keys to select/star quotes) so the popover shows scope rows; menus need a region capture, not -l |
| 2 | **H1 llm-pane-state** | 6 | 5 | Settings > LLM Provider with a chosen provider selected, a masked placeholder key, a pinned default model and a pinned 'Last verified' line; Azure's three fields filled. llmStatuses exists; the selection, key and model underneath are still the owner's real ones |
| 3 | **H2 cloud-import-scenarios** | 3 | 3 | New import scenarios beside storeScreenshot: docsList (Zoom, all seven columns, Opholdsstue titles, an Instant meeting, an Expires value), midBatch (one imported, one 62 percent, one queued, one short-read failure with Retry), mixedStatus (organiser name, Needs access, Unavailable, Not recorded on one list), signInAdminApproval (sign-in incomplete with the admin link) |
| 4 | **H4 provider-problem** | 3 | 0 | scene field providerProblem: outOfCredit + provider; sets ProviderProblemModel.debugForced from the scene, and an open step for its popover |
| 5 | **H3 run-state-frozen** | 2 | 1 | A project row held mid-run (stage, N of M, ETA) with no live run, plus a hover step so the stop cross shows |
| 6 | **H5 ai-consent-sheet** | 2 | 1 | open: aiConsent forces the first-run AI Analysis sheet in memory (today the capture passes -aiConsentVersion 99 to skip it) |
| 7 | **H7 ollama-pins** | 1 | 1 | scene field ollama {phase, ramGB, installed[], bytes} replacing the BRISTLENOSE_DEBUG_OLLAMA_* env vars, with the RAM figure and byte counts pinned |
| 8 | **H8 mcp-agents-seed** | 1 | 1 | Agent Access on for the project, a shared-but-not-open second project (antenna pale), Claude Desktop probe forced 'not installed' so the button reads Install Plugin, no token or handshake on screen |
| 9 | **H12 low-disk-pin** | 1 | 0 | pin free disk space under 10 GB so the Transcription pane shows the low-disk Whisper row |
| 10 | **H6 empty-index** | 1 | 0 | a scene with no project (empty projects index, nothing selected) landing on the empty main window; validate() currently requires a project |
| 11 | **H9 reanalyse-sheet** | 1 | 0 | open: reanalyse opens the Re-analyse confirmation over the window; needs the authored-work study variant (F4) |
| — | H11 multi-window | 1 (deferred) | 0 | two windows at fixed offsets; P3, drop unless wanted |

Everything else a shot needs that is **not** a hook change:

- **Web driver (B0 and W2/W3).** A second Playwright fixture path over the frozen study, element crops, key presses (`j x s t z`), hover, reduced motion, palette switch, and a `page.route` stub for `miro/status`. every one of the web shots (and the 13 ready hero pages) rides on it; it is design-screenshots.md step 1.2.
- **Terminal engine (T1).** A pty run in a clean config with a fake key, ANSI stripped, times and paths masked, deny-list swept, written as text. 10 text blocks, 6 hero pages. Check first whether a cached re-run of `bristlenose run` prints its stage lines without an LLM call; if not, the run transcript is captured once at the freeze.
- **Study content (F).** F2 Norman and AutoCode frozen in (one paid call, owner approval) gates 3 pages; F3 observer, journeys, video thumbnails gate the Sessions grid and transcript; F5 a signal flag (add a session, never edit output); F4 an authored-work copy of the study for the Re-analyse sheet; F6 two empty projects for the antenna.
- **Owner and text (O).** O1 palettes; O2 `welcome.subtitle` (only if the empty Welcome window is shot); O3 page-text drift (13 pages: LLM tab, 7 of 8, Browse Library, Colour stickies by and the rest, listed above in 'Where the docs disagree'); O4 whether a text transcript counts as the image on CLI pages.

### Realistic count

- **37 pages, 53 firm shots: 43 pairs (86 files) and 10 text blocks.** Genuinely new captures after reuse: about 51 scenes, since two firm entries are pure reuse (`export-clips-menu-web`, `the-pipeline-cli-progress`).
- Deferred, not counted: `windows-two-windows`, `read-transcripts-follow-along`, `send-to-miro-board-form-mac`, `miro-app-result-board`, `languages-report-content-de`; conditional: `keyboard-shortcuts-quote-edit`; manual retake: `miro-app-panel-retake` (the stale Miro panel).
- Not counted either: per-language docs (English first), the home rows (§1) and the store set.

### Order of work

**The ten pages whose hero is cheapest and most valuable first**, all `ready` (no new hook; they need only the frozen study and the web driver, plus `settings:` panes that exist). Ordered by how early a reader meets the page, then by reuse:

1. **first-analysis** (`first-analysis-quotes-page`): the first page a new user follows; one web crop.
2. **export-quotes** (`export-quotes-menu-web`): the most-visited task page; the same capture gives `export-clips` its crop free.
3. **install** (`install-settings-transcription`): the first page everyone reads; `settings:transcription` exists (default row now, low-disk variant later with H12).
4. **keyboard-shortcuts** (`keyboard-shortcuts-focus-selection`): three looks the tables name and never show; key presses only.
5. **share-report** (`share-report-export-dialog`): a privacy default the reader should see before they send a report.
6. **welcome** (`welcome-feedback-modal`): the invitation page for friends; one dialog.
7. **appearance** (`appearance-palette-edo`): four captures of one three-card scene; pane shot waits on O1.
8. **anonymous-analytics** (`anonymous-analytics-settings-general`): `settings:general` exists; a trust page that shows the real switch wording.
9. **how-it-works** (`how-it-works-quotes-overview`): a crop of the capture the store set already needs.
10. **miro-app** (`miro-app-export-tab`): offline of Miro, no stub; also shows the fish heading the stale panel image lacks.

Next in the same ready tranche: `export-clips` (free from 2), `languages` (`settings:appearance`, Language row only), `send-to-miro` (needs only the route stub). That is 13 hero pages from the first tranche.

**Then, in this order:**

1. **H1 llm-pane-state**: one capability, six hero pages (the three provider pages, azure, configuration), and cloud-or-local if the owner wants it, and the biggest cluster of 'LLM tab' text fixes (O3) lands with it.
2. **Freeze content F2, F3, F5, F7** (one paid AutoCode call, needs the owner's approval): `use-codebooks`, `tag-for-meaning`, `codebook-frameworks`, `read-transcripts`, `signals` heroes, 5 pages.
3. **H2 cloud-import scenarios**: `import-recordings`, `recording-permissions`, `teams-admin-approval` heroes (one fixture file, three pages).
4. **H10 open-popover-or-menu**: unlocks nine pages' second shots (Export popover on three pages, Switch Session, out-of-credit, Ollama download, windows menu) and the `windows` hero.
5. **T1 terminal engine**: 10 text blocks, 6 hero pages in one afternoon once the engine runs.
6. **H3, H5, H4, H7, H8, H6, H9, H12**, one page each (H5 also gives `privacy`, H3 `the-pipeline`).
7. **Owner-blocked and deferred last:** O1, `appearance-settings-pane`, the Miro retake, `cli-pipeline-stage` (its symbols have no legend), the five deferred shots.

### Rulings for the owner

1. **O4:** does a text transcript, styled as a terminal panel, count as 'an image' on CLI-only pages? Recommended yes (copyable, no theme pair, cannot drift). If no, those six pages need a rendered terminal image in both themes.
2. **O1:** which of the eight palettes are public. Until then the Settings ▸ Appearance pane is shot cropped to the Language row only.
3. **`cloud-or-local`:** show `set-up-claude-llm-pane` (free) or keep it image-free as a pure decision page.
4. **Approval for the one paid AutoCode run** at the freeze (F2). Everything else here is free.


---

## 1. Homepage (`content/index.html`): the feature rows and their carousels

Twelve feature rows, in page order. Today each image is a hand-made PNG in `assets/shots/` (IKEA data), shown through a fixed **slot** (669 px wide on a 1531 px viewport) with a per-image pan and zoom recorded in `assets/shots/framing.json` (`fx`, `fy` focus point in %, `z` zoom). Carousels are `.shot-carousel` groups; none of the images has alt text today (the markup has no `alt`, only a group `aria-label`). **Every image below is to be re-shot on Opholdsstue, light and dark, with its framing re-recorded.**

Rule for a carousel: each slide is one **step of what the row's sentence promises**, in the order the sentence reads, and each must be understandable alone. A single-image row shows the end state.

| # | Row | Today | Slides it should have (state to photograph) |
|---|---|---|---|
| H1 | Star your favourite quotes (single) | `quotes.png` | One slide: Quotes lens grouped by theme, three quotes starred, one hidden-quote ghost visible, sentiment badges, participant codes, a timecode. Includes the hover state of one star. |
| H2 | Watch the moment, word by word (carousel, 2) | `transcripts-player.png` ×2 | (1) Quotes lens with the cursor on a quote's timecode; (2) the player open on the transcript with the **current word highlighted**, ten seconds of context around it. Needs the player paused mid-word, a deterministic frame. |
| H3 | Manual and automatic tag codebooks (carousel, 3) | `tags-ai.png`, `codebooks.png`, `tags.png` | (1) a quote with hand-applied tags and the tag picker open on the user's own hierarchy; (2) the Codebook panel with the Bristlenose UXR Codebook applied and the AI-suggested tags on quotes; (3) the confidence threshold control with a few borderline suggestions to review. Dark frame for slide 2 per the store plan. |
| H4 | Signal in the noise (single) | `signals.png` | Signals lens with several cards, one expanded showing the score's three parts. Readable at card size. |
| H5 | Talk to your data from your AI agent (single) | `agents.png` | Settings ▸ MCP Agents with agent access on for the project (Bristlenose's own screen, never another company's window). Words carry the rest. |
| H6 | Export a standalone report (carousel, 2) | `standalone-report.png`, `export-report-menu.png` | (1) Export menu open in the toolbar with "Export HTML" ringed; (2) the exported file open in a browser (no path or username in the address bar), read-only, controls hidden. |
| H7 | Send quotes to a Miro board (carousel, 3) | `miro.png`, `miro-dialog.png`, `miro-ready.png` | (1) the Send to Miro sheet in Bristlenose; (2) the progress/ready state; (3) the board in Miro with sticky notes grouped by theme and coloured by sentiment, unaltered (the one allowed third-party shot; fictional data; no board names or tokens). |
| H8 | Cut video clips from the recordings (carousel, 2) | `spreadsheet-menu.png` (wrong file for this row, to fix), `clips.png` | (1) the Export menu with the clips command; (2) Finder window with the clip files named by participant code and timecode. |
| H9 | Import video from Teams, Meet and Zoom (single) | `import-teams.png` | The Teams import sheet with eleven rows, eight interviews ticked; the fixture `.storeScreenshot`. |
| H10 | Twenty-one languages (single) | `languages.png` | The same Quotes view in one non-English UI, or the language setting with the list; decide which tells "analysis is in the UI language" better. Needs a localised study (design doc, step 4). |
| H11 | Mine and refine (single) | `serve-mode.png` | Quote edit state: a quote mid-edit, tag filter active, a participant name being corrected. Distinct from H1 (this is the working view, not the starred end state). |
| H12 | Export to a spreadsheet (carousel, 2) | `spreadsheet.png`, `spreadsheet-menu.png` | (1) the Export ▸ spreadsheet menu; (2) the CSV opened in Numbers/Excel with participant code, section, theme, sentiment, tags, timecode columns, anonymised. |

Also on the page, not images: the "Also in Bristlenose" list and the hero (`hero.mp4`, `hero-poster.jpg`). The hero is a video and out of scope here.

**Problems visible already:** H8 uses `spreadsheet-menu.png`, which is the spreadsheet row's picture; `spreadsheet-menu.png` is used twice; no image has alt text; H2 repeats one file twice; H10 cannot be made until a localised study exists.


---

# Part 2. Docs pages

**Read Part 0 first: its verdicts override the 'No screenshot: words suffice' lists in these three groups.** Group A: install, first analysis, running, importing, files and the pipeline. Group B: provider set-up, agents, privacy, languages, appearance, shortcuts. Group C: transcripts, tagging and codebooks, signals, sharing and export, Miro. Heading levels are as the three authors wrote them, one level down.

## Screenshot needs, group A (14 pages)

Rules applied: D1 ladder (words > inline glyph > cropped screenshot > nothing), the necessity test, the D2 channel rule, tight crops, light+dark pair, English only, one study (Opholdsstue, sessions p1-p3). Never depict a provider console, Microsoft/Google/Zoom consent or file-picker screens, Entra, or any other third-party UI.

Strings below were read from `bristlenose/locales/en/desktop.json` and `common.json`. Page text was read from the website repo's `docs-src/`.

### Totals and conventions

- **11 image shots** (native 9, web 2; each is a light+dark pair). One (`windows-two-windows`) is P3 and can go without loss.
- **6 terminal transcripts**, which I recommend publishing as **fenced text blocks, not PNGs**. A transcript on the ladder is words: copyable, no theme pair, no font churn. They are captured by the pipeline from one real frozen run and pasted in, so they cannot drift from the app. They are listed in the tables with engine `terminal` and marked `TEXT`.
- Shared opening rule for the native shots: they need the Debug scene hook (`BRISTLENOSE_DEBUG_SCREENSHOT_SCENE`, step 2.1 in design-screenshots.md). Seeds that exist today: `_DIAGNOSTIC_FIXTURE`, `_OLLAMA_PHASE`, `_SUBSCRIPTION`, `_ALPHA_DAYS`, and `FixtureCloudSource(.storeScreenshot)`. Anything marked HARD needs a new scene seed or fixture variant, named in the row.
- **Two content problems to settle before any shot:**
  1. `welcome.subtitle` reads "...on your laptop, nothing uploaded." That conflicts with the project's own rule (the analysis is an outbound LLM call). Do not photograph the Welcome window until that string is changed. None of my shots needs it, and I chose the empty main window for that reason (see `first-analysis-empty-window`; confirm the empty-window state does not show the subtitle).
  2. The healthy `bristlenose doctor` output prints a key fragment (`sk-ant-...gAA`) and a real install path. The transcript must be captured in a clean config with a fake, obviously-test key, then swept by the deny-list.

---

### 1. install

**Purpose:** get Bristlenose onto a Mac, Windows PC or Linux box and confirm it works.

Mostly command blocks; the install steps are all words and code. The two app-side moments that a reader cannot predict get a shot.

| id | Supports (quote, heading) | App state to photograph | Crop | Engine | Why it earns a shot |
|---|---|---|---|---|---|
| `install-settings-transcription` | "**Settings ▸ Transcription ▸ Download Now** starts it." (macOS desktop app) | Mac window, Settings, **Transcription** tab. Whisper row in the low-disk state: `whisperLowDisk` "Less than 10 GB free" (the page's own threshold; pass `{{size}}`) with the **Download Now** button visible. Engine picker shows the recommended default. Window in front, no sheet open. Theme: pair. | The settings pane's content area, tab strip included so "Transcription" is visible. Exclude the title bar's traffic lights if they add nothing; exclude the desktop behind. | native | The sentence names a control in a pane the reader has never seen; this is also a *silent wait* state (the app does nothing until pressed), the one place a reader would otherwise think the download is broken. Words name the path, but only the picture shows the row that explains why nothing is happening. **HARD-ish:** needs a low-disk scene seed (a fake free-space value). The `modelDownload.lowDiskPill` state exists in the app, so a seed for free-space is likely small. |
| `install-doctor` `TEXT` | "`bristlenose doctor`", heading *Verify the installation* | Terminal. Command `bristlenose doctor` run in a clean config with a fake test key and a cached model. Output as the app prints it: FFmpeg, FFprobe, Transcription, Whisper model, API key (masked), Network, PII redaction, Disk space..., ending "All clear." | Whole output, from the version line to "All clear." Strip the shell prompt and real paths. | terminal (as text) | The prose lists what it checks; the output shows what *healthy* looks like, so a reader can compare. Cheaper and better as a code block than as an image. **HARD:** machine-specific (paths, free disk, Homebrew line); needs a clean, pinned environment and the deny-list sweep. Network line needs either a stub or the reachable provider, so mask the latency figure. |

**No screenshot: words suffice**

- Mac `.dmg` steps 1-3, including "downloaded from the Internet... click **Open**": a macOS system dialog, not our UI. It also differs by macOS version.
- Toolbar progress of the model download ("the toolbar shows its progress"): the `modelDownload.title` "Downloading Whisper" popover is a mid-download state, hard to hold still, and the page is not about it. P3 candidate only; if wanted, scene seed for a frozen download model. Not counted.
- First-launch AI disclosure ("after you accept the AI disclosure"): the `aiConsent` sheet "AI Analysis" belongs on the privacy page; reuse its shot id from there if one exists, do not duplicate.
- All Homebrew, winget, PowerShell, Snap, Fedora, pipx and uv blocks: code blocks. Windows Terminal and Linux terminals are not our surface.
- Windows on Arm and VC++ runtime notes: words.

---

### 2. first-analysis

**Purpose:** walk a first-time user from a folder of recordings to reading quotes in the report, Mac or CLI.

| id | Supports | App state | Crop | Engine | Why it earns |
|---|---|---|---|---|---|
| `first-analysis-empty-window` | "Drag the folder onto the sidebar." (step 2, macOS app) | Mac window, project window with **no projects**: sidebar empty (its "Drag a folder here" hint was removed 15 Dec 2026) and the main area showing `chrome.welcomeBody` ("Drag a folder of interview recordings into the sidebar, or click + New Project to start."). Nothing selected. Theme: pair. | Whole window (this is the one hero), at the window's own size. No desktop. | native | The sentence is positional ("onto the sidebar") and a first-time user does not yet know which part is the sidebar or what a drop target looks like. Orientation shot for the first page of the product; the window chrome is the subject. **Check:** confirm this empty state does not show `welcome.subtitle` (problem 1 above); if the Welcome window *is* this state, hold the shot until the string is fixed. |
| `first-analysis-quotes-page` | "You start on the **Quotes** page." (step 4); "Click the star on a quote" | Web report, **Quotes** lens of Opholdsstue, scrolled to the first section. Three quote cards from p1, p2 and p3 (participant codes visible), **one starred**, the rest not. No search text, no tag filter, no hover. Theme: pair. | Crop to the first section heading and its three cards. Exclude the toolbar and sidebars (they differ by channel; see D2). | web | The page promises "Each quote is something a participant said", and a new reader has no picture of a quote card, a participant code, or a star's on/off look. The star glyph is document body, so it is correct in both channels. **Note:** the inline star glyph (`:icon[star]:`) can carry the click instruction in prose; the shot is for the card, not the star. |
| `first-analysis-cli-run` `TEXT` | "`bristlenose run interviews`" (step 2, Command line) | Terminal transcript of a successful run on the three-session Opholdsstue folder, final state of the stage lines with checkmarks, ending with the summary and cost line. Not the animated spinner mid-state. | From the command line to the summary. Strip the prompt and any machine path. | terminal (as text) | Tells the reader what a good run prints, ending with the report link to open, which the prose only says. As text it costs nothing in two themes. **HARD:** the run spends LLM calls; a shot must never do that. Capture once, at the Opholdsstue freeze (design step 1.1), in a pty, strip ANSI, mask the elapsed-time and cost values or accept that they are frozen. This is the same capture as `the-pipeline-cli-progress`; see page 12. |

**No screenshot: words suffice**

- Step 1 (put recordings in a folder): words; the file-naming idea is better as a three-line text tree (`p1.mp4`, `p1.vtt`, `p2.m4a`) than as a Finder shot. Proposed in `supported-files` below.
- Step 3 (open the report: the app's project row, or the link the command line prints; files under `bristlenose-output/`): words.
- Step 2 progress "on the project's row": covered by `run-an-analysis-sidebar-progress`; cite that id rather than shoot a second copy.

---

### 3. run-an-analysis

**Purpose:** start, watch, stop and repeat an analysis, in the Mac app or on the command line.

| id | Supports | App state | Crop | Engine | Why it earns |
|---|---|---|---|---|---|
| `run-an-analysis-sidebar-progress` | "a ring and a status line such as 'Transcribing · 7 of 8 · ~1 min left'" (step 2); "click the **×** on the ring" (step 3) | Mac window, sidebar showing the Opholdsstue project row **mid-run, hovered**: ring with the × stop affordance, subtitle "Transcribing · 2 of 3 · ~1 min left" (stage string `stage.transcribe` + `sessionsCount` + `etaMinutes`; use the 3-session numbers, not the page's 7 of 8). Two other idle rows above or below are fine, but data stays fictional and Danish-shop-flavoured. Theme: pair. | Sidebar column only, from the "+ New Project" header down to the end of the project list. Exclude the report pane. | native | Two things words cannot place: that the ring *is* the progress control, and that the × only appears on hover. **Check on the real app** whether the hovered row keeps its status line; if the × replaces the ring or the line, take two crops (idle-running and hovered) instead of one. **HARD (mid-run):** the app must be held in a frozen mid-run state. Needs a scene seed for "running, stage=transcribe, 2 of 3, eta 1 min" driven from fixed values, no live run. The page's own example text ("7 of 8") then needs a one-line edit to match, or the shot will disagree with it. |
| `run-an-analysis-reanalyse-sheet` | "choose **Project → Re-analyse…**; the app says what of your own work... that would discard" | Mac window, the Re-analyse confirmation over the Opholdsstue window: title `reAnalyseConfirmTitle` "Re-analyse “Opholdsstue”?", body `reAnalyseRebuild_other` ("Bristlenose will transcribe and analyse all 3 interviews again from scratch."), loss header `reAnalyseLossHeader` "Your work on this study will be discarded:", and a loss list, for example "2 starred quotes", "1 edited quote", "3 tags", "1 renamed speaker". Buttons **Re-analyse** and Cancel, Cancel not the default (house rule). Theme: pair. | The sheet alone, plus a sliver of the window behind it only if the sheet's edge needs context. | native | This is the page's single consequential moment: "what would it discard" is exactly what words cannot show, and the reader will see this sheet before an irreversible act. The list is the product's honesty about loss. **HARD:** the frozen Opholdsstue study must carry authored work (stars, an edit, tags, a renamed speaker). The frozen copy is pristine analysis output, so a **second variant of the study with seeded user work** is needed; the migration head must be recorded for it like the pristine copy. |

**No screenshot: words suffice**

- Drag a folder onto the sidebar / New Project card: covered by `first-analysis-empty-window`.
- "**+ New Project** (or **File → New Project**, ⌘N)": a plus glyph in the sidebar header is a shared metaphor (D2) and the menu path is named. Words, with `:icon[plus]:` if desired.
- "When it finishes, the report opens": the report itself is shown on `first-analysis-quotes-page`.
- Command-line options (`--llm gemini`, `--redact-pii`, `--clean`, `-w small`, resume, `serve`): code and words.
- The sentence "Transcribe-only and analysis-only runs are not available in the app": words.

---

### 4. welcome

**Purpose:** invite a friend to try Bristlenose, and say how to send feedback.

| id | Supports | App state | Crop | Engine | Why it earns |
|---|---|---|---|---|---|
| `welcome-feedback-modal` | "Pick a face, write a line, send." (Get help, From a report) | Web report, feedback dialog open: heading `feedback.heading` "How is Bristlenose working for you?", the five faces (Frustrating, Needs work, It's okay, Good, Excellent) with **Good** chosen, message box with placeholder "Tell us what's useful and what needs fixing..." empty or with a short fictional line, the anonymous note ("Anonymous — only your rating, your message and the Bristlenose version are shared."), **Send**. Theme: pair. | The dialog only. Exclude the report behind it. | web | "Pick a face" cannot be understood from words alone, and the anonymous note is a trust fact the page should let the reader see before they send. The same dialog opens from the footer in both channels (the page says so). **Check** whether **Help ▸ Send Feedback...** opens this web dialog or a native sheet; if native, add no second shot, the words say the two land in the same inbox. |

**No screenshot: words suffice**

- Report footer "**Feedback** link, next to **Report a bug**": named controls; a footer crop is almost empty and carries a version string that would age. Words.
- **Help → Send Feedback...** menu: words.
- TestFlight invite, GitHub issues, email: third-party or text; none depicted.
- "How to try" steps: links.

---

### 5. windows

**Purpose:** open several windows on one study or several studies in the Mac app.

| id | Supports | App state | Crop | Engine | Why it earns |
|---|---|---|---|---|---|
| `windows-two-windows` (P3, optional) | "Each window keeps its own lens, its own sidebars and its own scroll position" | Two app windows on Opholdsstue, offset so both title bars show: one on the p2 transcript, one on the Quotes lens. Titles as the app writes them, including the number suffix when two would read alike. Theme: pair. | Both windows together, tight to their union. This **breaks the "one window per shot" habit**; justified because the page is about windows. | native | Shows the idea and the title numbering at once. The risk is cost: arranging two windows in the Tart guest is not in the single-window capture path. If it cannot be done by the scene hook (two windows is a new scene feature), drop it; the page reads fine without. **HARD:** needs multi-window scene support and an offset layout. |

**No screenshot: words suffice**

- **File ▸ New Window** (⌘⌥N) and **Open in New Window** from the sidebar's context menu: named menu items. The difference between the two verbs is semantic, not visual.
- "Open in New Windows" on a folder: words.
- "Opens on the Welcome screen": words (and see problem 1 above).

---

### 6. cli

**Purpose:** reference for every command, option and exit code.

| id | Supports | App state | Crop | Engine | Why it earns |
|---|---|---|---|---|---|
| `cli-pipeline-stage` `TEXT` | "`bristlenose pipeline` — Show which models each pipeline stage currently uses." (Commands table); `--stage` (options) | Terminal, `bristlenose pipeline --stage quote_extraction`, with the Claude key configured and no other provider, in a clean config. Output as printed: the provider groups, a model per line, the check marks, the dots, "untested", "(default · current)". | The whole output block. | terminal (as text) | The command's output uses symbols (✓ ● ○ ?) and states that the table never explains, so the reader cannot guess what they mean. A text block lets them read the legend by example. **HARD:** output depends on installed providers and cached models, and a Gemma or Ollama line may appear unasked. Needs a clean config (`no_local_llm_config`-style) and a **content check on the symbols** with the owner before publishing, because the page does not say what ✓ ● ○ ? mean. Do not invent a legend. |

**No screenshot: words suffice**

- All of the command and option tables, exit codes, `--lang` ordering: tables are the right form.
- The `✗ <folder> doesn't exist...` line and the `Transcribed 3 sessions` / `Read 3 sessions` strings are already quoted in the page text; adding an image repeats them.
- `status`, `configure`, `use`, `codebooks`: their output is not described anywhere on the page and no sentence needs it.

---

### 7. configuration

**Purpose:** the settings the command line reads, from where, and in what order.

No shots. Reasons:

- It is a precedence list, a variable-setting block and three tables. All words and code.
- The info box points Mac readers to **Settings** (⌘,). The Settings window is shown on the per-provider setup pages, where it earns its place; showing it here would duplicate them and drift towards depicting a provider's key flow.
- A `.env` file or shell session is not our surface.

---

### 8. import-recordings

**Purpose:** list the meetings recorded in Teams, Meet or Zoom and fetch their recordings into a project (Mac app only).

| id | Supports | App state | Crop | Engine | Why it earns |
|---|---|---|---|---|---|
| `import-recordings-list` | "Each row is a meeting. The columns are **Meeting**, **Scheduled**, **Recorded**, **Size**, **Transcript**, **Expires**, and **Status**." (Read the list) | Mac window, **Import from Zoom** (`windowTitle`), signed in, Window = Last 30 days, Filter empty, **Project: New Project...** (or Opholdsstue). Six rows with fictional Opholdsstue meeting titles ("Opholdsstue interview p1" etc.), with **Transcript** showing "Available" and "Expected", **Expires** populated on at least one row, one **Instant meeting** row, one ticked row, footer arithmetic ("6 meetings · 5 recordings · 4 you can fetch · 1 imported..."), the **Import 3 Recordings** button enabled. Theme: pair. | The whole import window. The page walks from Window to Filter to columns to footer to Project to Import, so the whole window is the figure. | native | This is the page's central object, and the prose spends five paragraphs describing parts of it. One picture of the whole window anchors every later sentence. Zoom is the platform that can show **all seven columns** (Meet drops Expires; Teams has no Transcript fetching). **HARD:** `FixtureCloudSource(.storeScreenshot)` is the model but is built for the store; a docs variant must (a) use Opholdsstue names, (b) fill all seven columns, (c) include an **Instant meeting** and an **Expires** value, (d) hide all real attendee and organiser names. Attendee emails never appear in the shot. Check the deny-list covers that fixture. |
| `import-recordings-progress` | "Rows download a few at a time, each showing its own progress, and **Stop** halts one row"; "A row that fails can be retried" | Mac window, same import window **mid-batch**: one row *Imported*, one row *Downloading... 62 percent* with its **Stop** control, one row *Queued*, one row **failed** with "Only part of the file arrived." (`errorShortRead`), footer with "1 failed", the **Retry 1** button visible. Theme: pair. | The list's rows and the footer bar, cropped below the toolbar. | native | Per-row progress, a per-row Stop, and Retry are three controls that exist only in this state, so the page can only describe them. The failed row doubles as the evidence for "a truncated download is reported rather than analysed". **HARD (mid-state):** a fixture variant with a frozen download progress and a seeded short-read error. This is a new fixture state (the store fixture shows a calm list). Keep a single scene so both shots share one window size. |

**No screenshot: words suffice**

- **File ▸ Import ▸ Microsoft Teams... / Google Meet... / Zoom...**: named menu items; a File menu crop adds no information.
- Sign-in state ("Not signed in" and **Sign in with Microsoft / Google / Zoom**): the labels are quoted. The platform's own sign-in page is third-party and must not be depicted.
- Teams admin approval, Google Workspace restriction, Zoom plan notes: words, and they have their own pages.
- Window and Filter controls: part of `import-recordings-list`; no separate shot.
- **Partial list** footer and Zoom "Cloud recording off" empty state: words (both strings are quoted); each needs a special fixture and does not change what a reader does.
- **Settings ▸ Accounts** (Connect / Disconnect): words. The disconnect alert is also words; the revocation caveat lives in an info box.
- Zoom video-version and recording-settings advice: that is Zoom's settings screen. Never depicted.
- "What leaves your machine": words.

---

### 9. recording-permissions

**Purpose:** explain every "can't fetch" status on a row, per platform, and what to do.

| id | Supports | App state | Crop | Engine | Why it earns |
|---|---|---|---|---|---|
| `recording-permissions-status-column` | "Someone's name... They organised the meeting"; "**Needs access**"; "**Needs a paid plan**"; "**Unavailable**" (table, *What the status column is telling you*) | Mac window, **Import from Microsoft Teams**, signed in. Five rows, each in a different state: a named organiser in place of the checkbox (fictional name), **Needs access**, **Unavailable**, **Not recorded**, and one normal row with a checkbox. Needs a paid plan appears only as a blanket on Meet (`blanketNotOnThisPlanTitle`), so it cannot sit in this window; leave it to the table. Theme: pair. | The leftmost column (checkbox or name), Meeting and Status; drop Size, Expires and Recorded if the crop gets wide. Keep it tight. | native | The page's whole job is to let a reader match what is on their screen to a row in the table. Words cannot show "their name instead of a checkbox", which the Meet section also leans on. **HARD:** a mixed-status fixture; the real app produces each status from a different platform condition, so this needs a seeded source that returns all four on one list. If any single status needs a state the fixture cannot give, drop that row, not the shot. |

**No screenshot: words suffice**

- Google's own file picker ("You approve the files themselves"): third-party UI. Never depicted. The sentence describes it fully.
- Microsoft, Google and Zoom settings, Teams channel/SharePoint storage, Drive, Entra: third-party.
- Per-platform paragraphs and the "When nothing else works" paragraph: words.
- Blanket cards (`blanketNotRecordedTitle`, `blanketNeedsScopeTitle` and friends): each explains itself; the page uses the status words, and the blanket cards are the app's own text, not a puzzle.

---

### 10. teams-admin-approval

**Purpose:** a page to hand to IT, so they can approve Bristlenose's Teams import once.

| id | Supports | App state | Crop | Engine | Why it earns |
|---|---|---|---|---|---|
| `teams-admin-approval-copy-link` | "Send this page to your IT team" (For the researcher, step 1) | Mac window, **Import from Microsoft Teams**, the sign-in-did-not-finish state: title `signInIncompleteTitle` "Sign-in didn't finish", detail `signInIncompleteDetailAdminLink` ("...copy the link for your IT team: sign-in won't complete until they approve it."), and the buttons **Try Again** and **Copy Link for IT**. Theme: pair. | The state panel and its two buttons; exclude the (empty) list behind. | native | The app has a **Copy Link for IT** button that the page never mentions. The shot shows the reader what to press, and the researcher side is the only part of this page that is Bristlenose's own surface. **Content gap to flag, not a shot task:** add one sentence to the page naming the button; a screenshot should follow the words, not carry the instruction (D1). **HARD (error):** needs a seeded sign-in failure with the admin-approval reason. The `FixtureCloudSource` has sign-in states; check whether it already models "incomplete with admin approval", else add a variant. |

**No screenshot: words suffice**

- Microsoft's "Need admin approval" and consent screens: third-party, and they redesign without notice. The prose names the text a reader will see.
- Entra admin centre, Enterprise applications, Admin consent requests, the permissions table, the consent link: third-party console. All words and tables. Never depicted.
- "How to remove it": words.
- The application details table: a table, not a picture.

---

### 11. supported-files

**Purpose:** list what files Bristlenose reads and how they group into sessions.

No image. One text addition is worth making:

| id | Supports | Content | Engine | Why |
|---|---|---|---|---|
| `supported-files-folder-tree` `TEXT` | "Files that share a name stem are treated as one **session**. For example, `p1.mp4` and `p1.srt`..." (*How files become sessions*) | A three-line tree of the study folder: `p1.mp4` + `p1.vtt` (one session), `p2.m4a` (a second), `p3.docx` (a third, a Teams transcript). Rendered as a fenced block, not a Finder picture. | terminal / `tree` over a fixture folder | Shows "same stem = one session" and "a transcript skips transcription" in one picture the words only describe. As text it is copyable and has no theme pair. The fixture's real folder is the source so the names cannot drift. |

**No screenshot: words suffice**

- Format table, "Files outside the list", the `.txt` note: tables and words.
- Skipped or unreadable files named with a reason: the app shows these as a "Files not analysed" panel (`pipeline.diagnostic.header.failedUnusableInput`, reasons such as `no_audio`: "No sound in this file — there is nothing to transcribe."). That is a troubleshooting-page shot, not this page's; if a troubleshooting page defines one, cite its id here. Not counted.
- A Finder window of the folder: OS chrome, versioned, and a tree does the job.

---

### 12. output-files

**Purpose:** what `bristlenose run` writes into `bristlenose-output/`, and what not to share.

| id | Supports | Content | Engine | Why |
|---|---|---|---|---|
| `output-files-tree` `TEXT` | "`bristlenose run` writes its results into a `bristlenose-output/` folder *inside* the folder you analysed." | The real tree of the frozen Opholdsstue output, two levels deep, including `bristlenose-opholdsstue-report.html`, `.md`, `people.yaml`, `sessions/`, `transcripts-raw/`, `assets/` and the hidden `.bristlenose/` shown (as a listing with hidden files on). Generated by `tree -a -L 2` or equivalent from the fixture. | terminal / text | The table lists names; the tree shows *where* they sit relative to the recordings, and makes the hidden `.bristlenose/` visible, which the warning depends on. Generated from the real output, so it cannot go stale. **Mind:** show the project name part of the filename as the frozen study's slug, and exclude `.bristlenose/` internals below one level. |

**No screenshot: words suffice**

- The file table, the `-p "Onboarding study"` example, and the warning about `.bristlenose/`: words and a warning box. A screenshot of the hidden folder would invite the thing the warning forbids.
- Finder view of the folder: OS chrome.

---

### 13. the-pipeline

**Purpose:** the 12 stages in order, what runs where, resuming, and cost.

| id | Supports | Content | Engine | Why |
|---|---|---|---|---|
| `the-pipeline-cli-progress` `TEXT` | "knowing the order helps when reading progress output or resuming an interrupted run" (intro); "`~$0.46 (est.)`" (*Cost*) | The same Opholdsstue run transcript as `first-analysis-cli-run`, shown **in full**: every stage line with its checkmark and timing, then the summary with the estimated cost line `~$0.xx (est.)`. | terminal (as text) | The page's opening promise is that the list helps the reader *read progress output*; without the output the promise cannot be checked. It also shows the "est." wording. **HARD:** same single capture as page 2 (never spend an LLM call). The terminal's stage names are the CLI's own and do not match the 12 stages or the Mac's six-stage status line; **do not reconcile in the shot**, but flag for the page writer that the three vocabularies differ (see CLAUDE.md gotcha on stage vocabularies). |

**No screenshot: words suffice**

- The numbered stage list, the stage 5/6 privacy note, resume and `--clean`: words. A flow diagram is a different asset class (not a screenshot) and not requested.
- Mac status stages ("Finding topics", "Grouping themes", "Building report"): shown inside `run-an-analysis-sidebar-progress`; the page does not need its own.

---

### 14. cloud-or-local

**Purpose:** help a researcher choose between a cloud model and a local one (Ollama).

No shots. Reasons:

- It is a decision page: what a cloud model sees, the trade-offs of local, which to pick. All argument and measurements.
- The obvious picture would be Settings ▸ **LLM Provider** with its two groups (`groupCloud` "Cloud AI Providers", `groupOnDevice` "On-Device AI"). That belongs on the setup guides, where the reader is actually choosing, and each of those pages sits next to a provider's own console (never depicted). Do not duplicate it here.
- Timings and measurements are text; a chart of them is a different deliverable, not a screenshot.

---

### Shot count

| Group | Count |
|---|---|
| Image shots, native | 9 (`install-settings-transcription`, `first-analysis-empty-window`, `run-an-analysis-sidebar-progress`, `run-an-analysis-reanalyse-sheet`, `windows-two-windows` P3, `import-recordings-list`, `import-recordings-progress`, `recording-permissions-status-column`, `teams-admin-approval-copy-link`) |
| Image shots, web | 2 (`first-analysis-quotes-page`, `welcome-feedback-modal`) |
| **Image shots, total** | **11** (each light and dark = 22 files) |
| Terminal transcripts rendered as text | 6 (`install-doctor`, `first-analysis-cli-run`, `cli-pipeline-stage`, `supported-files-folder-tree`, `output-files-tree`, `the-pipeline-cli-progress`) |


### Hard-to-produce summary

| Shot | What is hard | Setup that produces it |
|---|---|---|
| `install-settings-transcription` | free-space state | scene seed for a low free-space value |
| `run-an-analysis-sidebar-progress` | mid-run, hovered | scene seed for a frozen run state (stage, count, eta) and a hover step |
| `run-an-analysis-reanalyse-sheet` | study with authored work | a second frozen Opholdsstue variant with stars, an edit, tags, a renamed speaker, plus its migration head |
| `windows-two-windows` | two windows | multi-window scene support |
| `import-recordings-list`, `-progress`, `recording-permissions-status-column` | cloud source states | docs variants of `FixtureCloudSource` with Opholdsstue names, all seven columns, mixed statuses, a frozen mid-download and a short-read error |
| `teams-admin-approval-copy-link` | sign-in error | fixture variant for "sign-in incomplete, admin approval" |
| every `TEXT` transcript | needs one real LLM run, never repeated | capture at the Opholdsstue freeze, pty plus ANSI strip, clean-config doctor, deny-list sweep of the text |

### Content issues to hand back to the page writers

1. `welcome.subtitle` says "nothing uploaded"; wrong against the project's own stance. Fix before the Welcome window is photographed.
2. `teams-admin-approval` does not mention the **Copy Link for IT** button; add a sentence, then take `teams-admin-approval-copy-link`.
3. `run-an-analysis` quotes "7 of 8" in its example status; the shot will say "2 of 3". Either change the example or accept both.
4. `cli` and `the-pipeline` show three different stage vocabularies (12 stages, CLI progress lines, six Mac status labels). Not a screenshot problem, but the transcripts will make it visible.
5. The `bristlenose pipeline` symbols (✓ ● ○ ?) are not explained on the `cli` page.


## Screenshot needs, group B (providers, agents, privacy, appearance, shortcuts)

Pages: set-up-claude, set-up-chatgpt, set-up-gemini, set-up-azure, set-up-ollama, set-up-other-providers, connect-an-agent, anonymous-analytics, privacy, languages, appearance, keyboard-shortcuts, redact-pii.

Method. Rules from `design-screenshots.md` (necessity test, one study, light+dark pair, English only, tight crops) and Part D of `design-docs-system.md` (D1 ladder, D2 channel rule, D3 SF Symbols, D4 third-party consoles are never depicted). Every label below was read from `bristlenose/locales/en/desktop.json` and `settings.json`, and from the Swift sources named. Every shot is captured in both themes, so "theme" is only noted where it matters.

**Result: 14 firm shots (each a light+dark pair) plus 1 conditional. Six of the thirteen pages need no new shot (ChatGPT, Gemini, privacy reuse another page's id; other-providers, languages, redact-pii need none).**

| Page | New shots | Reuses |
|---|---|---|
| set-up-claude | 2 | none |
| set-up-chatgpt | 0 | 2 |
| set-up-gemini | 0 | 2 |
| set-up-azure | 1 | none |
| set-up-ollama | 2 | none |
| set-up-other-providers | 0 | none |
| connect-an-agent | 2 | none |
| anonymous-analytics | 2 | none |
| privacy | 0 | 1 |
| languages | 0 (1 deferred) | none |
| appearance | 4 | none |
| keyboard-shortcuts | 1 (+1 conditional) | none |
| redact-pii | 0 | none |

### 0. Findings that change what gets shot (page and product disagree)

These need fixing in the page text before or alongside the shots. A screenshot would show the product's truth next to a page that says otherwise.

1. **Tab name.** Claude, ChatGPT, Gemini and Azure say "go to the **LLM** tab". The tab is **LLM Provider** (`settingsTabs.llm`); the Ollama page already says it correctly.
2. **Palettes.** `appearance` lists two palettes (Default, Edo). The Mac picker (`AppearanceSettingsView.swift:78-86`) offers eight: Default, Edo, Edo 3, Edo 4, Catppuccin, Gruvbox, Rosé Pine, Solarized. Check whether the other six are meant to be public. Until then do not shoot the Settings picker; the palette shots below show only the two the page names.
3. **Azure warning.** `set-up-azure` says the Azure key is "not verified when you store it". That is true of `bristlenose configure azure`. The Mac pane does validate: the strings `azureEndpointMissing`, `azureEndpointScheme` and `azureNotFound` exist in `llmSettings.validation`. The warning belongs in the Command line fork only.
4. **Ollama errors.** The troubleshooting table quotes CLI-style text ("Couldn't reach Local (Ollama)..."). The Mac pane says "Ollama isn't reachable at {{url}}. Start it with `ollama serve` or open the Ollama app." and "Ollama is reachable but has no models pulled. Run `ollama pull gemma4:e4b` to add one." Add the Mac wording as words (a table row), not a picture.
5. **Default models.** The pages say `gpt-4o` and `gemini-2.5-flash`. `LLMProvider.swift` carries different defaults for the Mac app. Confirm which default each channel really has before the page repeats them (not a shot matter, but the pane hero will show the Model row, so it must agree).
6. **Out of scope but relevant.** `miro-app.md` has four screenshots of Miro's own UI. Part D4 and the brief say third-party consoles are described, not depicted. That page is not mine; flagging it so the pipeline plan does not inherit the exception.

### 1. The provider pattern (claude, chatgpt, gemini, azure, ollama)

All five pages follow: get a key on the provider's site, set a spend limit, add the key in Bristlenose, run.

| Step | Whose UI | Shoot? |
|---|---|---|
| Sign in, create a key, copy it (platform.claude.com, platform.openai.com, aistudio.google.com, Azure portal, Foundry) | Third party | **Never.** Words only. Part D4: login walls, redesigns without notice, and the Azure page itself says Microsoft is renaming these pages. |
| Set a spend limit (Anthropic Spend limits, OpenAI Limits, AI Studio Spend, Azure cost management) | Third party | **Never.** Words and link. |
| Buy credit (Billing pages) | Third party | **Never.** |
| Settings, LLM Provider, choose provider, paste key, validated, "Use this provider" | **Bristlenose (Mac)** | **Yes, one shared hero.** |
| What it looks like when the credit runs out mid-run | **Bristlenose (Mac)** | **Yes, one shared shot.** |
| `bristlenose configure <p>`, `--llm`, `doctor` | Terminal | **No image.** Paste real output as a text block (copyable, never goes stale as pixels, no locale problem). |

#### Shared Bristlenose-side set

Two shots, owned by the Claude page, cited by id from ChatGPT and Gemini. Same scene, so one capture serves three pages. Do **not** parameterise by provider: that is three near-duplicates differing in one row. The caption says "shown with Claude; the pane is the same for each provider". The pattern in the pill and the pane is the same for every provider; the reader generalises.

Rejected members of the set, with reasons:

- **Key field close-up.** The hero already shows the masked field. A second crop of the same pixels is a duplicate.
- **"Checking..." / "Online" status crops.** A dot and one word. Words give the exact label ("Online", "Checking…", "Invalid key", "Out of credit", "Spend limit reached", from `llmSettings.status.*`).
- **Invalid key and spend limit failure shots.** Same reason: the label plus one sentence of cause is words, and the sentence names the provider, so the shot would be wrong on four of five pages. Put the exact status labels into each troubleshooting table.
- **Key rejected pill, network-blocked pill.** Words.

##### Shot 1 (shared): the provider pane

| Field | Value |
|---|---|
| id | `set-up-claude-llm-pane` |
| Page, supports | set-up-claude, "Select **Claude** and paste your key into the **API Key** field" (heading: Add the key to Bristlenose, macOS app). Also set-up-chatgpt and set-up-gemini, same step. |
| Surface, state | Mac window, Settings, **LLM Provider** tab (`settingsTabs.llm`). Left sidebar with the two groups **Cloud AI Providers** (Claude, ChatGPT, Gemini, Azure OpenAI) and **On-Device AI** (Ollama). Claude row selected and active (filled checkmark), status caption **Online**. Other rows dimmed with **Not set up**. Right pane: **Status** section ("Use this provider" toggle on, the Keys and Portal buttons, status dot **Online**, "Last verified" line), **API Key** section with the key field showing masked bullets (**never toggle Show API key**), **Model** section showing the default. Concurrency slider can stay below the crop. |
| Data | No visible key. The field shows bullets only, from a fictional stored placeholder that never validates against a real account. Pin the clock so "Last verified" is stable, or crop it out. Model row shows whatever the shipped default is (see finding 5). |
| Theme | Both. Native chrome, so the Mac window's own light and dark. |
| Crop | The whole Settings window content (sidebar and detail). It is a dialog hero, which D1 allows; the point is the two-pane layout and where the key goes. Exclude the window's desktop surroundings. Exclude the lower Concurrency section if the window is tall. |
| Engine | native |
| Why on the ladder | Words cannot show that providers are a sidebar list with a radio-style active marker, that "active" and "selected" are different things, and that the key field is in the right pane. The step has three verbs (select, paste, wait) in two places. |
| Hard to produce | **Yes.** An "Online" status needs a real verified key. In a guest with a fake placeholder key the real check returns Invalid key. **Needs a new scene seed**: a status overlay in the style of `AzureSettingsFixture.swift` (reads `statusFor` and `failure(for:)` at read time, never writes real validation state, Debug-only behind `DistributionChannel.exposesDebugTools`), generalised from Azure to every provider and driven by the scene file (`llmStatus: {anthropic: online, ...}`). The stored key must go into an isolated Keychain in the guest; never script Keychain deletion. |

##### Shot 2 (shared): out-of-credit notice

| Field | Value |
|---|---|
| id | `set-up-claude-out-of-credit-notice` |
| Page, supports | set-up-claude troubleshooting, "A run fails with a billing or credit error"; set-up-chatgpt, same row; set-up-gemini, "Requests fail with a payment error (HTTP 402)". |
| Surface, state | Mac project window, toolbar, with the provider-problem pill reading **Claude · no credit** (`outOfCredit.pill`) and its popover open: title **Claude is out of credit**, body **Add credit to run new analysis or coding.**, buttons **Add funds…** and **Switch provider…**. |
| Data | Opholdsstue open in the window behind. No provider key or balance appears anywhere. |
| Theme | Both. |
| Crop | Pill and popover only, with enough toolbar for the pill's position to read. Exclude the sidebar and the report. |
| Engine | native |
| Why on the ladder | The row says "run fails". The reader's actual problem is **where does the app tell me, and what do I click?** The pill's place in the toolbar and the **Add funds…** button are not obvious from prose. This is the only place the Mac app hands the reader to the provider's Billing page, so it replaces having to describe that page. |
| Hard to produce | **Yes.** Error state. Existing mechanism: `ProviderProblemModel.debugForced` (Diagnostics menu, Debug builds) already forces the pill. **The scene hook must set it from the scene file** (`providerProblem: outOfCredit`, provider Claude). `BRISTLENOSE_DEBUG_DIAGNOSTIC_FIXTURE` scenarios (`showcase_failed_auth_burst` and similar) show the auth case; check whether any covers out-of-credit before adding one. |

Caption on the ChatGPT and Gemini pages: "Shown with Claude. The notice names your provider." Honest and cheap.

### 2. set-up-claude

Purpose: get a Claude API key, cap spend, add it to Bristlenose (Mac or CLI) and run an analysis.

| id | Supports | State, crop, theme | Engine | D1 reason |
|---|---|---|---|---|
| `set-up-claude-llm-pane` | "Select **Claude** and paste your key" | Shared Shot 1 above | native | see above |
| `set-up-claude-out-of-credit-notice` | "A run fails with a billing or credit error" | Shared Shot 2 above | native | see above |

No screenshot: words suffice.

- Before you start (account, prepaid credit, API account separate from Pro): prose and links.
- Get an API key, Set a spend limit: third-party consoles; never depicted.
- "The key is validated in the background and stored in your macOS Keychain": a Keychain Access picture would be a second third-party UI; words.
- Command line steps, `bristlenose configure claude`, `--llm claude`, `bristlenose doctor`: Terminal. Replace the bare commands with real captured output as text blocks (key prompt, hidden input, the `doctor` line for Claude). A picture of a terminal adds nothing a code block does not, and cannot be copied.
- The three-place key lookup order (env var, `.env`, credential store): prose or a small list.
- "`Invalid API key`" row: CLI text. Add the Mac label "Invalid key" in the same row (words).
- Spend-limit failure (Mac label **Spend limit reached**, `llmSettings.status.keySpendLimit`): add one troubleshooting row in words; no shot.

### 3. set-up-chatgpt

Purpose: same as Claude, for ChatGPT (OpenAI), with prepaid billing and a hard monthly limit.

| id | Supports | State, crop | Engine | D1 reason |
|---|---|---|---|---|
| `set-up-claude-llm-pane` (reuse) | "Select **ChatGPT** and paste your key" | Caption "shown with Claude" | native | as shared Shot 1 |
| `set-up-claude-out-of-credit-notice` (reuse) | "A run fails with a billing or credit error" | Caption "shown with Claude" | native | as shared Shot 2 |

No screenshot: words suffice. Everything third party (key page, limits page, billing overview, the minimum purchase), and the CLI steps, as in section 2. "The balance can take a few minutes to update" is prose.

### 4. set-up-gemini

Purpose: same, for Gemini (Google), with the warning that only a paid-tier key is safe for interview material.

| id | Supports | State, crop | Engine | D1 reason |
|---|---|---|---|---|
| `set-up-claude-llm-pane` (reuse) | "Select **Gemini** and paste your key" | Caption "shown with Claude" | native | as shared Shot 1 |
| `set-up-claude-out-of-credit-notice` (reuse) | "Requests fail with a payment error (HTTP 402)" | Caption "shown with Claude" | native | as shared Shot 2. The Mac reads a 402 as out-of-credit, so the same notice appears. Confirm by running the Gemini 402 path once. |

No screenshot: words suffice.

- The paid-tier warning (**Use a paid-tier key for interview material**): a policy statement. No picture could show a Google terms page legitimately, and it is the most important sentence on the page; leave it as the `warn` block.
- Free tier vs paid tier, quota errors, ten-minute overshoot: prose. Whether a key is paid-tier is visible only on Google's site.

### 5. set-up-azure

Purpose: connect a model deployment in your own Azure subscription, using three values (endpoint, key, deployment name) from the Azure portal.

| id | Supports | State, crop, theme | Engine | D1 reason |
|---|---|---|---|---|
| `set-up-azure-pane` | "In the **Azure Settings** section, fill in the **Endpoint**, **Deployment name**, and **API version**." (heading: Add the configuration, macOS app) | Mac window, Settings, **LLM Provider**, **Azure OpenAI** selected (row's icon is the Azure one). **API Key** section with masked bullets. **Azure Settings** section (`azureSection`) with three fields: **Endpoint URL** `https://my-resource.openai.azure.com/` , **Deployment name** `my-deployment-name`, **API version** `2024-10-21`. These are the page's own example values: fictional, and the picture then agrees with the page's code block. Status line: **Online** via the scene overlay (or **Not set up** if the overlay is not ready; do not shoot a failing state). Crop: the detail pane only, from the Status section down through Azure Settings; exclude the sidebar. Note the Azure pane is the tallest in the app (about 792pt, per `AzureSettingsFixture.swift`), so check the crop fits. Both themes. | native | The page's whole premise is "three values from the portal". The pane is the **only** place they land, and the labels differ from the portal's: the picture is the map from portal term to Bristlenose field (notably **Deployment name**, which the page stresses is not the model name). Words alone name the fields but cannot show their order or the extra API-version field. |
| Hard to produce | Same status overlay as shared Shot 1, extended to Azure. Existing: `AzureSettingsFixture` only provides failure states and is "tester-facing and English by decision"; its wording is proposed text, not shipped, so **do not shoot it**. The ready state needs the new overlay. |

No screenshot: words suffice.

- Where to find the three values (Keys and Endpoint, Foundry deployments): third-party portals; the page already refuses to depict them and says labels are moving. Keep it that way.
- Azure billing and quotas: prose.
- The `404` / `DeploymentNotFound` row: add the Mac sentence in words, "Azure endpoint or deployment not found (404). The key is fine — check the endpoint URL and deployment name." (`azureNotFound`). No shot; the `AzureSettingsFixture` could produce it, but its wording is not shipped.
- PowerShell and bash environment-variable blocks, `bristlenose configure azure`, `doctor`: Terminal text.

### 6. set-up-ollama

Purpose: run the analysis on an open model on your own computer, with an honest account of the cost in time, quality and memory.

| id | Supports | State, crop, theme | Engine | D1 reason |
|---|---|---|---|---|
| `set-up-ollama-model-chooser` | "The list is chosen for your Mac's memory: it marks the recommended model and dims models your Mac doesn't have the memory for." (heading: Set up, macOS app, step 2) | Mac, Settings, **LLM Provider**, **Ollama** selected under **On-Device AI**, with the chooser open: title **Choose your on-device model**, body **Tuned to your Mac (32 GB RAM). Bigger models are smarter but need more memory; all are a sizeable download.** Rows with tags **recommended**, **balanced**, **best quality**, a **needs N GB** row dimmed for a model too large, and download sizes **~N GB download**; groups **Already on this Mac** / **Download**; the **Use …** button naming the highlighted model. Pin the memory figure to **32 GB** so it matches the page's measured Mac and the page's "32 GB: Gemma 4 26B" row. Both themes. Crop: the chooser plus its title; exclude the Settings sidebar. | native | The page describes a UI behaviour in one sentence ("marks the recommended model and dims…") and a reader cannot picture the list. This is the one decision point of the Mac path, and it is tied to a table of memory sizes elsewhere on the page. |
| Hard to produce | **Yes.** `OllamaCatalog.recommendedTag()` and the "Tuned to your Mac" figure depend on the host's RAM, and the guest's is not 32 GB. The existing `BRISTLENOSE_DEBUG_OLLAMA_PHASE=choosing` opens the chooser without Ollama, but the scene must also **pin the RAM figure** and the installed-models list. Check whether `BRISTLENOSE_DEBUG_OLLAMA_TAG` does the former. Do not shoot a real catalogue state from the guest. |
| `set-up-ollama-download-progress` | "Progress shows under the **Model** row, and in the toolbar while the model downloads." (step 4) | Mac window, a project open, the toolbar pill reading **Downloading 9.5 GB**-style text (`pillDownloading`), with its popover open: title **Downloading gemma4:e4b** (`downloadingTitle`), progress **4.2 GB of 9.5 GB** (`bytesProgress`). Both themes. Crop: pill and popover with the toolbar around it; exclude the report. | native | The sentence is about **where** to look for progress, and the page has no other picture of mid-run state. Without it the reader may not know that a 9.5 GB download is under way. |
| Hard to produce | **Yes.** Mid-run progress. Existing seed `BRISTLENOSE_DEBUG_OLLAMA_PHASE=downloadingDeterminate` forces this state with no daemon. Pin the byte counts so the picture is stable. |

No screenshot: words suffice.

- Time, quality and memory tables, the "What you give up" list: data, not a picture.
- **Get Ollama…** and "Finish installing Ollama" (`needsTitle`, `waitingTitle`): one button and a browser tab. Words. The browser page is ollama.com; never depicted.
- Troubleshooting rows (status text and CLI errors): words; add the Mac wording (finding 4).
- CLI: `ollama pull`, `export BRISTLENOSE_LOCAL_MODEL=...`, `bristlenose run ... --llm local`, `doctor`: Terminal text.
- The Ollama app's context-length slider: a third-party app's settings; never depicted.

### 7. set-up-other-providers

Purpose: reach Mistral, DeepSeek, OpenRouter and others through any-llm from the command line.

**No screenshots.** The page is CLI only ("the macOS app uses its built-in providers"), and the only surface is Terminal. Reasons: the page is a sequence of commands and typed values; the code blocks already show the commands; every provider console it links to is third party. What the page lacks is real output, and that is text: capture `bristlenose configure any-llm` (with the key pasted hidden, so nothing sensitive can print), the run's first line (`Analysis: mistral:mistral-large-latest via any-llm → Mistral`) and the `doctor` result as text blocks by a Terminal-engine capture script. That would be a text transcript, not an image, and needs no theme pair or alt text.

### 8. connect-an-agent

Purpose: connect Claude Code, Claude Desktop, ChatGPT or Codex, or any MCP agent, to an analysed project and ask questions in the agent's own window. Mac app and CLI.

| id | Supports | State, crop, theme | Engine | D1 reason |
|---|---|---|---|---|
| `connect-an-agent-sidebar-antenna` | "An antenna glyph on the project's row shows it is shared — solid while the project is open (reachable now), pale while it isn't." (heading: Install and start, Mac app, step 1) | Mac window, sidebar only, three project rows: **Opholdsstue** (selected, open, **solid** antenna), a second project with a **pale** antenna (shared, not open), and a third with no antenna. Names: Opholdsstue plus two fictional, plainly empty projects (a seed needs two additional empty fixture projects; no second analysed study is needed). Both themes. Crop: the three rows and their antenna glyphs; exclude the toolbar and the window frame. | native | The sentence distinguishes **two states of one glyph** (solid, pale), and the antenna is Mac-only by design (D2) and a native SF Symbol, so it can only be a crop of our own sidebar (D3: screenshot yes, redraw no). An inline `:icon[]:` is therefore unavailable, and words cannot convey "solid versus pale". |
| `connect-an-agent-mcp-settings` | "Open **Settings → MCP Agents** ... click **Install Plugin…**" (step 2) | Mac, Settings, **MCP Agents** (`settingsTabs.mcpAgents`), **Claude Desktop** chosen in the **Agent** picker (the picker lists Claude Desktop, Claude Code, ChatGPT & Codex, Generic MCP). **Anonymise** switch at the top, **off**. The header **Agents only see open projects**. The project table with columns **Access**, **Project**, **Sessions**, **Last asked**: Opholdsstue, **Active** group, 3 sessions, **Last asked: Never**. The plugin row with the **Install Plugin…** button in its not-yet-installed state, and its hint **Adds Bristlenose to Claude Desktop as a plugin. Claude Desktop will ask you to confirm.** Both themes. Crop: the whole pane. | native | This one pane carries three claims on the page: the per-project table, the single Anonymise switch ("one switch at the top ... applying to everything agents read, off by default"), and the install button. Words describe them in three paragraphs; one picture shows them and their relationship. It also resolves where "pick the tab for yours" lives (the picker). |
| Hard to produce | **Moderately.** State needs: Agent Access on for Opholdsstue (the scene can set the register), the Claude Desktop extension **not installed** (so the button reads Install, not Update or Reinstall; `MCPExtensionState`), and no real handshake file or token on screen. The guest must have no Claude Desktop, but then the pane may show the **"Claude Desktop isn't installed — download it from claude.com"** link instead of the button. That is a different state: decide which to shoot, and keep the install-ready state by faking the app-present probe in the scene. |

No screenshot: words suffice.

- "Right-click it ... choose **Turn On Agent Access**": a context menu with one item; words (`menu.project.turnOnAgentAccess`). The antenna shot covers what it does.
- **Bristlenose → Connect an Agent…** menu item: words.
- **Claude Desktop**, ChatGPT, Codex, Claude Code windows, the "Unknown developer" label, the plugin confirm window, ChatGPT's plugin page, the answers an agent returns: **third-party UI, never depicted** (Claude Desktop is named in the brief). The page already describes them well, including what "Unknown developer" means.
- The macOS "allow access to data from other apps" prompt and the Files & Folders block: the system's own dialogs, not producible on demand, and the text is in `claudeDesktopPromptNote` / `filesFoldersNote`. Words.
- `claude mcp add ...`, JSON and TOML config blocks, `bristlenose serve` output with the MCP address and Bearer header: Terminal and text. The `<your token>` placeholder must stay a placeholder; never capture a real token. If the output block is regenerated from a real run, scrub it first.
- ChatGPT tab note ("ask in **Work** mode, start with **@Bristlenose**"): words, even though it is on screen in the pane's ChatGPT tab.
- "Try asking": a list of questions.
- Update Plugin…, Reinstall, Move-to-Applications warning states: words; each is one sentence on the page.

### 9. anonymous-analytics

Purpose: say exactly what the Mac app's daily news check sends, what is kept, and how to switch it off.

| id | Supports | State, crop, theme | Engine | D1 reason |
|---|---|---|---|---|
| `anonymous-analytics-settings-general` | "**Check bristlenose.app for news** is on unless you turn it off." and "**Send analytics** is off unless you choose it" (headings: The daily news check; Analytics; Turning them off, `Settings ▸ General`) | Mac, Settings, **General** tab (`settingsTabs.general`). Crop to the two rows: **Check bristlenose.app for news** (on) with its line **Once a day. News and community events appear in Welcome.** and **Send analytics** (off) with **Version information, how often you open Bristlenose, and whether you subscribe. No identifier. Nothing from your projects.** Include the **What's sent?** link and **Privacy** link if they sit on those rows (`news.whatsSent`, `news.privacy`). Exclude the project-folder and notifications rows. Both themes. | native | The page's claim rests on two defaults (news on, analytics off) and on wording the user will read at the switch. Showing the real rows is the proof, and the page is a trust document: the reader should see that the switch text is the page's text. A word-for-word match is also easy for a reviewer to check. |
| `anonymous-analytics-first-run-disclosure` | "The first check waits until you have answered the first-run disclosure." and "off unless you choose it, on first run or in Settings" | Mac, first launch, the **AI Analysis** sheet (`aiConsent.title`): the intro, the **Sent** list (transcripts, speaker codes, analysis requests, discussion guides), the **Never sent** list (recordings, your edits and tags), **Supported providers**, and the **Send analytics** choice with **Details.** link, **unchecked**; button **Continue**. Both themes. Crop: the whole sheet (a dialog hero, D1 rung 3). Also consumed by **privacy** (below). | native | The page says the user answers a disclosure "on first run", and never shows it. This is also the clearest single statement of what leaves the machine, in the app's own words, and a reader deciding whether to trust the app should see it. |
| Hard to produce | **Fresh state is the setup.** A wiped container (the guest approach) puts the app in first run with the disclosure unanswered, so no new seed is needed. Pin the window so the sheet is not cut off by the smallest screen. |

No screenshot: words suffice.

- The request lines (`GET .../app/news?s=1...`), the values table, "what is never sent", "what is kept", the counting rules: text and tables. They are the content. A picture of them would be worse.
- The **Managed by your organisation** state and the `news.enabled` / `news.counts` keys: producing the state needs a configuration profile on the Mac (managed preferences), which the guest cannot give without MDM. The sentence ("Settings then shows the row as **Managed by your organisation**") says it. Skip. If a shot is ever wanted, a `defaults`-seeded managed domain in the guest is the route, but only for an IT audience.
- The Welcome window with a news item (`BRISTLENOSE_DEBUG_NEWS_URL` could seed one): decorative and it would look like marketing.

### 10. privacy

Purpose: the mechanical account of when data leaves the machine, how keys are stored, serve mode, meeting-account import and anonymisation.

| id | Supports | State | Engine | D1 reason |
|---|---|---|---|---|
| `anonymous-analytics-first-run-disclosure` (reuse) | the heading "When data leaves the machine" and the cloud-provider bullet ("The transcript text is sent to the provider you configured... Audio and video are never sent.") | As section 9 | native | The sheet is the app's own **Sent / Never sent** statement. Place it once, near the top of the list, with the caption "What the Mac app tells you the first time it runs". Not repeated further down. |

No new screenshots. Everything else on the page is a list, a mechanism or a policy, and several parts concern third parties.

No screenshot: words suffice.

- The long list of cases, serve mode (127.0.0.1, token), credential storage, local activity log (`llm-calls.jsonl`): prose. A hidden folder in Finder would add nothing.
- **Importing from a meeting account**: Microsoft, Google and Zoom sign-in screens are third-party consoles; never depicted. The Bristlenose import window shows invitee names, which are exactly what the study data must not carry. Skip.
- Miro, Claude Desktop, ChatGPT: third-party; words.
- **The anonymisation boundary.** Considered and deferred: the switch exists in three places (web **Export report** dialog: "Remove participant names from labels", whose hint says "Names spoken inside quotes are NOT removed"; the Mac **Anonymise** item with hint "Remove participant names"; the MCP Agents pane). The right owner for an image is the export page (not in my set), and the three labels differ (a wording inconsistency worth a decision). Do not shoot it for privacy.

### 11. languages

Purpose: list the 21 interface languages, show how to set one, and separate the interface language from the recordings' language and from report content.

**No screenshots now.**

- The language table: words, already complete.
- The picker (**Settings ▸ Appearance ▸ Language**, `language.legend`; description "Controls the display language of the interface. Report content is not translated."): a popup menu of language names. One line of prose names it, and the app's own relaunch alert (`language.relaunchTitle`, "Menus update after you relaunch.") is the next screen anyway. Words.
- `--lang fr`, `--whisper-language es`, `BRISTLENOSE_WHISPER_LANGUAGE`: Terminal text.
- Interface in another language: images are English-only by decision (D5, the screenshot plan's "Docs language").

**Deferred, blocked on Phase 4.1 (a German study analysed in German).**

| id (proposed) | Supports | State | Engine | Reason |
|---|---|---|---|---|
| `languages-report-content-de` | "Quotes are always verbatim... Section and theme text follows your interface language" | A German study, Quotes lens: section titles in the interface language, quotes in the participant's. | web | This is the one claim on the page that is really visual: two languages in one report. It breaks the English-only rule, so it is a documented exception and cannot exist before the localised study does. Not counted above. |

### 12. appearance

Purpose: recolour the interface (palette), pick light, dark or system, choose the Mac typeface, and use Focus Mode for reading quotes.

Channel rule (D2): palette and Focus Mode change the **document body** (quote cards, badges), which is rendered by the SPA in both channels, so these shots use the **web engine** and are valid for both Mac and CLI readers. Crop strictly to report content: the native sidebar and toolbar are chrome and must stay out, since the palette description says it "recolours the whole app" and the native chrome may differ.

Common scene: Quotes lens, one section heading and **three Opholdsstue quote cards** (card 1 with two tag chips and a sentiment badge, card 2 starred, card 3 plain), 1 column, no panels open. Same three cards in every shot on this page so the pairs compare.

| id | Supports | State | D1 reason |
|---|---|---|---|
| `appearance-palette-default` | "**Default** — matches your Mac's system colours." (Colour palette) | Palette **Default**, via `BRISTLENOSE_PALETTE` or the report's own setting. Both themes. | The page's whole point is how the two look. "Washi-paper backgrounds and Prussian-blue ink" is evocative, but unusable as a guide. Default and Edo only: see finding 2. |
| `appearance-palette-edo` | "**Edo** — a warm palette of washi-paper backgrounds and Prussian-blue ink" | Palette **Edo**, same cards. Both themes. | As above. Shot as a pair with the default, side by side on the page: that is a shot pair, then also the light and dark pair, so **four images**. |
| `appearance-focus-mode-off` | "Focus Mode recesses everything that isn't the quote." | The three cards in the normal state, identical crop. | The "before". It is cheap: the same capture as the on state with one key not pressed. |
| `appearance-focus-mode-on` | "Tag chips, sentiment badges, timecodes, context lines and the card outline itself fade to a faint trace" | Press `z` on the Quotes lens; wait for the fade (about a third of a second) to finish before the capture. Same cards. | Words describe a **degree of fading** ("faint trace") that no sentence can calibrate, and the page then spends four bullets on its consequences (blank band where chips were, stars recede). The reader needs to see the band. Wait for the animation to settle; set reduced motion in the driver so it is instant. |

Both Focus shots in both themes, and the page's note that the keyboard cursor takes an accent ring in dark mode does not need its own shot.

No screenshot: words suffice.

- **Light and dark** ("follows your system's light or dark setting"): every reader knows what dark mode looks like. The docs site itself shows each shot in the reader's theme. Rejected as failing the necessity test. (If the owner wants a single both-themes figure, that needs a site feature, a figure that shows both files at once rather than switching, and is a website decision.)
- **Typography** (SF Pro or Inter): the difference is real but small at docs-shot size, so a pair would show a difference only on close inspection. Words.
- The Settings pane itself (**Application appearance**, **Colour palette**, **Typography**): the picker lists eight palettes, the page names two (finding 2), so the picture would contradict the page. Words, and the sentence "In **Settings → Appearance**" is enough.
- `bristlenose serve --palette edo`, `BRISTLENOSE_COLOR_SCHEME`, PowerShell: Terminal text.
- The inline settings glyph: `:icon[settings]:` is already rung 2.

### 13. keyboard-shortcuts

Purpose: a reference table of keys for moving through quotes and marking them up, in the Mac app and in the browser report, with a note on how quote editing works.

This is a reference page; most of it is two tables, which are the right medium. The two worth a picture are about states that the tables name without showing.

| id | Supports | State, crop, theme | Engine | D1 reason |
|---|---|---|---|---|
| `keyboard-shortcuts-focus-selection` | "Star the focused quote", "Toggle the focused quote's selection", "Extend the selection in reading order" (key tables) and "The arrows move by what you can see... `←` and `→` to the ones either side" | Quotes lens, window wide enough for **two columns**. Four Opholdsstue cards in a 2x2 grid. The driver presses `j` to put the cursor on card 1, `x` to select it, `j` `j` for card 3, `s` to star it, and `x` on card 4 after `j`, leaving: one card with the **keyboard cursor**, two **selected**, one **starred**. (Press real keys; the scene needs no seed.) Mouse parked outside the crop. Both themes. Crop: the 2x2 grid; no sidebar, no toolbar. | web | The tables use "focused", "selected" and "starred" as three different words for three different looks, and never show them. The page also asks the reader to understand that **geometry and reading order diverge in a second column**; the 2x2 grid is where the two columns appear, so it grounds that paragraph too. Not tied to a channel: document body (D2). |
| `keyboard-shortcuts-quote-edit` **(conditional)** | "Click a quote's words to edit them, or drag one of its brackets to trim it." (heading: Editing a quote) | A quote of two paragraphs in edit mode with the caret in the second paragraph and the **trim brackets** visible. **Verify in the running app first**: it is not clear from the source that the brackets are visible in a still state (they may appear only on hover or drag). If they need a pointer hover, set the hover with the driver; if they appear only mid-drag, **drop this shot** and add a sentence. | web | The sentence names a control ("one of its brackets") that a reader has never seen. Show it only if it can be photographed honestly. |

No screenshot: words suffice.

- The two key tables, the Mac menu-bar table: tables; text.
- The **Quotes** menu, `⌘F` Find, `⌘1`-`⌘7`, `⌘⌥S`: menu items a reader finds in the menu bar. A menu crop would multiply with each locale and gets stale as the menu changes. Words.
- "They are inactive while you are typing in a text field": a rule; words.
- Reading order vs geometry diagram: would need annotations that are not screenshots. Considered a diagram, rejected: the 2x2 shot already shows the geometry, and the prose has the rule.
- Browser-only `⌘.` alternative for `\`: words.

### 14. redact-pii

Purpose: turn on PII redaction (command line only), say what it catches and misses, and where the audit trail is.

**No screenshots.** It is a command-line feature with no surface to photograph in the Mac app ("The Mac app doesn't offer it"). Words and text already do the job:

- `bristlenose run interviews --redact-pii`: a code block.
- What redaction looks like in the report: this is the only visual gap, and it is a **words gap**. The page never says what a redacted passage reads as. The placeholders are fixed in `s07_pii_removal.py` (`_ENTITY_MAP`): **[NAME]**, **[PHONE]**, **[EMAIL]**, **[ADDRESS]**, **[CARD]**, **[SSN]**, **[NHS]**, **[ID]**, **[ACCOUNT]**, **[IBAN]**, **[IP]**, **[URL]**, **[DATE]**. One sentence plus a short inline list beats a picture of a quote card with one bracket in it. Add the sentence; do not shoot. (Place names are deliberately not redacted; the page already says so.)
- `pii_summary.txt`: a text file in a hidden folder. Replace the prose with a short **text** excerpt in the file's own layout (Timecode, Type, Original, Replaced with, Score columns), using fictional values from Opholdsstue (an invented first name, an invented phone number in a clearly fake range, an invented email at `example.com`). The file holds re-identification keys by design (the project's rule), so the excerpt must be built from the fictional study, never copied from a real run.
- The warning that speaker identification runs before redaction: policy sentence; no picture.
- Presidio download (400 MB): prose.

### Appendix: seeds and setups the shots need

| Need | Exists today? | What to build |
|---|---|---|
| Provider "Online" with a masked placeholder key | **No** | A status overlay for every provider, in the style of `AzureSettingsFixture.swift` (read-time overlay, never writes real state, Debug and tester channels only), driven by the scene file. Fake key in an isolated guest Keychain. |
| Out-of-credit provider notice | **Partly** (`ProviderProblemModel.debugForced`, Diagnostics menu) | Let the scene file set it (`providerProblem: outOfCredit, provider: anthropic`). Check whether any `DiagnosticFixture` scenario has an out-of-credit variant. |
| Azure ready state | **No** (only failure fixtures, with proposed text) | Covered by the overlay above, extended to Azure's three fields; the fields themselves are plain text and need only values. |
| Ollama chooser | **Partly** (`BRISTLENOSE_DEBUG_OLLAMA_PHASE=choosing`) | Pin the Mac's RAM figure (32 GB) and the installed-models list so the recommended and dimmed rows match the page. Check `BRISTLENOSE_DEBUG_OLLAMA_TAG`. |
| Ollama download progress | **Yes** (`downloadingDeterminate`) | Pin the byte counts. |
| MCP Agents pane install-ready state | **Partly** | Scene sets Agent Access on for Opholdsstue; fakes the Claude Desktop-installed probe so the button reads **Install Plugin…**; ensure no handshake file or token reaches the screen. |
| Antenna sidebar | **No** | Two extra empty fixture projects; one of them shared but not open. |
| First-run disclosure | **Yes**, a wiped container | Fresh guest container; pin the window size. |
| Settings, General rows | **Yes** | Default state. |
| Appearance and Focus shots | **Yes** | Playwright drives palette (`BRISTLENOSE_PALETTE` or the setting) and presses `z`; set reduced motion so Focus is instant. |
| Keyboard shortcut states | **Yes** | Playwright presses `j`, `x`, `s`; a viewport wide enough for two columns. |
| Terminal output (configure, doctor, run, serve) | n/a | **Text, not images.** A capture script writes the transcript with a placeholder where any token would appear; assert that none of the output matches a key or token pattern before it is committed. |


## Screenshots needed: batch C (13 pages)

Pages read in full: read-transcripts, tag-for-meaning, use-codebooks, codebook-frameworks, signals, how-it-works, share-report, export-quotes, export-clips, send-to-miro, miro-app, academic-sources (bibliography; read headings plus the first sections), research-foundations. Rules applied: D1 ladder (words, then inline glyph, then crop, then nothing), necessity test, D2 channel rule, no third-party consoles, one study (Opholdsstue, sessions 1 to 3, p1 to p3, m1), light+dark pair for every docs shot, English only. UI strings were read from `bristlenose/locales/en/{common,desktop,enums}.json`, `frontend/src/components/ExportDropdown.tsx`, `MiroExportPanel.tsx`, `CodebookV2Sidebar.tsx`, the Swift `ExportPopoverContent` (`ContentView.swift` ~4526) and `miro-app/src/app.html`.

### Tally

- **Recommended catalogue entries: 14** (12 web, 1 native, plus one web crop of an existing scene).
- **Deferred or hard: 3** (follow-along playback, native Miro sheet, a result board in real Miro).
- Pages with no shot, on purpose: tag-for-meaning, codebook-frameworks, how-it-works, academic-sources, research-foundations.
- Existing miro-app shots: 4, all third-party-adjacent; 1 is stale (see the miro-app section).

### Conventions used in the tables

- **Pointer** says where the cursor is. Playwright and `screencapture -l` do not draw the cursor, so "pointer parked" means "moved off any row so no row shows hover".
- **Theme** is "pair" for every docs shot (light + dark, @2x).
- **Study data** is described as a requirement on the frozen Opholdsstue study. I cannot see its quotes, so I name what the shot needs the study to contain, never invent text. Where a name is needed I suggest Danish first names (Mette p1, Jonas p2, Ida p3) only if the study's `people.yaml` has none; the study's own values win.
- **Hard** marks a state that needs seed or setup beyond "open the lens".

---

### read-transcripts

**Purpose:** how to reach, read and play a session transcript, and how speaker codes, names and the user journey work.

Posture: has a `::: fork` (macOS app vs command line) for Switch session; the rest is report content (web engine).

| id | Supports (heading; sentence) | App state to photograph | Crop | Engine | Why it earns a shot |
|---|---|---|---|---|---|
| `read-transcripts-sessions-grid` | "Start from the Sessions lens": "lists every interview in the project, one row each" | **Web report**, Sessions lens, window wide enough that no column has dropped (the grid sheds surnames, then journey, then names as it narrows). Three rows: sessions 1, 2, 3. Speakers cell shows `p1`/`m1` badges with display names; session 2 also shows an `o1` badge (freeze requirement: give one session an observer, otherwise the page's `o1` example has no picture). Start cell shows time plus the user-journey chain (use whatever chain the pipeline derived; one session may have none, which also shows "not every session has one"). Sentiment sparkline per row. Duration, Interviews (source file name). Thumbnails need synthetic video frames (step 1.1b). Nothing hovered, no timeline row expanded. The session-timeline feature is parked and the page does not describe it: confirm its flag is off so no timeline toggle appears. | The grid table only, header row to last row, full table width. Exclude toolbar, sidebars and project name chrome. | web | A table of 7 columns is in words already, but the sparkline, the stacked badge+name cells and the journey chain are visual encodings the table cannot convey. |
| `read-transcripts-transcript` | "What's marked up in the transcript": the three bullets (full strength vs knocked back; moderator muted; margin annotations) and "Follow the user journey": "The chain sits in the transcript's sticky header" | **Web report**, transcript of the session whose pipeline output has a journey chain, a topic change, a sentiment, and at least one tag (one manual tag plus one framework tag if AutoCode is frozen in, so annotations show "topic, sentiment, tags"). Scroll so the sticky header (Session N name, participants named in full, journey chain with the current step highlighted) is visible above ~8 segments including: a moderator turn (muted), participant segments before/after a quote (knocked back), the quote's own segment (full strength, margin annotation beside the first segment). Land by scrolling, not by clicking a quote: arrival flashes the segment and the flash fades over seconds, so either wait it out or avoid arrival navigation. Timecodes and speaker codes visible per segment. No recording playing. Pointer parked. | Sticky header plus the segment run; full content width; exclude app sidebar and any right-hand gutter. | web | One picture carries three described encodings (strength, muted, margin annotations on change) and the header; words would need a paragraph each. |
| `read-transcripts-switch-session-popover` | "Switch to another session" (macOS app fork): "A **Switch Session** popover opens with every session" | **Mac window** (native chrome). Sessions lens or an open transcript. The **list button** in the toolbar has just been clicked; the popover is open anchored beneath it. Contents: **All Sessions** row at top (or "All 3 sessions"), then three rows, each with participant badge, session number, name, with duration and recording date beneath. One row has the keyboard highlight (arrow key down once). Search field untouched. Mouse pointer parked outside the popover, popover is transient so it stays open. | Toolbar button plus the popover, tight; exclude the rest of the window. | native (the web CLI dropdown is a different control) | Native chrome that no web engine can produce. Priority medium: the words enumerate the contents, but this is the only way a reader sees which toolbar button "the list button" is. |
| `read-transcripts-follow-along` | "Play the recording and follow along": "The segment being spoken **glows**, with a progress line" | **Web report** transcript mid-playback: one segment with `bn-timecode-glow`/`bn-timecode-playing` and the progress line, and one word with `bn-word-active`. **HARD, deferred.** (1) Playback runs in its own window and the classes are added imperatively by `PlayerContext`, so a plain page does not show it. (2) The info box states word highlighting needs word-level timings from Bristlenose's own transcription, and the Opholdsstue freeze is VTT-origin (no word timings), so the word highlight cannot be real. Options: freeze one session through real transcription on synthetic audio, then drive the real player to a seek point; or freeze the classes by script and say so in the manifest. Recommendation: skip until the freeze includes a transcribed session; words suffice meanwhile. | The glowing segment and two neighbours. | web | Visual, but the three behaviours are described precisely and glow is an animation state. Lowest priority. |

**No screenshot: words suffice**
- Column table, speaker-code table: the grid shot shows the badges; the tables are the reference.
- Full name vs display name, honorifics, clashes: pure naming logic. The tooltip for a shortened name is a browser `title` tooltip, which no screenshot captures.
- The pencil ("that's what the pencil is for"): use the inline glyph `:icon[edit]:` (`edit` maps to Pencil in `Icon.tsx`; document-body control, so the glyph is correct in both channels). The person picker it opens (roles, "That's Me", swap) is not described on this page.
- Where names come from; Open a transcript (three ways); Switch session on the command line (the sticky header's "Session 3" dropdown): one control, one sentence.
- Journey chain on its own: covered by `read-transcripts-transcript`.
- No recording: absence cannot be photographed.
- In a shared report: pointer to share-report.

---

### tag-for-meaning

**Purpose:** conceptual guidance on what to tag (coding, inductive vs deductive, meaning vs topic, consistency).

| id | Supports | State | Crop | Engine | Why |
|---|---|---|---|---|---|
| (none) | | | | | |

**No screenshot: words suffice.** The page is method, not interface. "Drag, rename, and merge tags in your own codebook" is the only UI claim, and it is covered by `use-codebooks-left-panel`. A picture of a tag named "Gave up before finishing onboarding" would be a chosen example, not evidence the words lack.

---

### use-codebooks

**Purpose:** the mechanics of tagging by hand, browsing and installing codebooks, switching them off, uninstalling, and AutoCode.

Posture: `::: shared` (report content, same in app and browser). All shots web engine.

| id | Supports | App state to photograph | Crop | Engine | Why it earns a shot |
|---|---|---|---|---|---|
| `use-codebooks-tag-picker` | "Tag by hand": "Suggestions come from your codebook, grouped and colour-coded" | **Web report**, Quotes lens, one quote card focused, `t` pressed, tag input open with a short prefix typed (pick a prefix at freeze time that matches tags in at least two groups, for example a Norman group and the researcher's own group, so two coloured group headers show). First suggestion has keyboard highlight. Needs Norman's codebook installed and switched on in the frozen study. Pointer parked; the caret in the field. Web engine can do it: focus the card, press `t`, type. | The quote card plus the open suggestion list below it. | web | Group headers and colour are what the sentence claims, and they are not guessable from words. |
| `use-codebooks-left-panel` | "Find your way around": "three groups: Manual tags, Default, Frameworks" and "Turn a codebook on or off" | **Web report**, Codebooks lens. Left panel shows the three sections as the UI words them: **Default auto-tags**, **Manual tags** (project-named), **Frameworks** (author under each title). Norman open and on, with a number on its row (count of proposals waiting); a second framework (for example Nielsen) installed and **switched off** with its row dimmed. Main pane shows the open codebook's header with the **Review** button beside the pending count. Pointer parked. | Left panel plus the top of the main pane (heading, count, Review button). | web | Shows the three groups, the switch on every non-own row, the pending count and the Review button in one frame; three separate prose sentences. |
| `use-codebooks-browse` | "Install a codebook": "Each codebook in the catalogue shows its title, its author, what it is for, and how big it is" | **Web report**, Codebooks lens, library view (the **Browse Codebooks** button was pressed; the view's heading is "Codebook Library"). Catalogue cards: at least one **not installed** (reads `N tags`, Install affordance) and Norman **installed** (reads `N tags · applied to N quotes in Opholdsstue`). Needs Norman's AutoCode run frozen in with some proposals accepted so the "applied to" figure is non-zero. | Two or three cards, one installed, one not; exclude the rest of the grid. | web | The installed vs not-installed card variants differ in one line of text that the page quotes; the shot shows the card layout. Note the figures `23 tags` and `28 tags · applied to 2 quotes in Ikea` are in the page text and will not match the picture. |
| `use-codebooks-autocode-review` | "AutoCode": "Reviewing gives you a confidence histogram with two thresholds" | **Web report**, the AutoCode review modal for the Norman codebook (title "AutoCode Review: The Design of Everyday Things"), opened from **Review**. Histogram with both threshold handles at their default positions, the three zones (Exclude / Tentative / Accept), the tally line, and the first rows of proposals. Needs a frozen AutoCode run (one paid LLM call at freeze time; fits "frozen studies, not live runs"). No handle being dragged, pointer parked. | The modal, whole. | web | The dual-threshold histogram is exactly what words cannot show; strongest shot on the page. |

**No screenshot: words suffice**
- Create and edit your own codebook (add, drag, rename, merge): interaction steps, not a state; the merge confirm is described in the page.
- Uninstall confirmation: the page lists exactly what the dialog warns of; a picture repeats it. (If wanted later: the sheet "Uninstall “…”?" with "This will be discarded:" is openable in the web engine once an AutoCode run exists.)
- Install, and the AutoCode progress chip ("✦ AutoCoding …"): **hard** mid-run state (the chip needs a run in progress; a seeded run record would be needed) for a small element described in one clause. Skip.
- Turn off: shown in `use-codebooks-left-panel`.

---

### codebook-frameworks

**Purpose:** what each shipped codebook is, who wrote it, and which question it suits.

| id | Supports | State | Crop | Engine | Why |
|---|---|---|---|---|---|
| (none) | | | | | |

**No screenshot: words suffice.** The page is a catalogue of authored frameworks; a picture of a tag list adds nothing the descriptions do not say, and the card layout is already shown in `use-codebooks-browse`. Each additional framework picture is also a deny-list and licence question (published authors' tag text). Nothing to maintain is the better outcome.

---

### signals

**Purpose:** the seven sentiments, what a signal card summarises, how a signal is measured and the Win/Problem/Niggle flags.

| id | Supports | App state to photograph | Crop | Engine | Why it earns a shot |
|---|---|---|---|---|---|
| `signals-cards` | "Signal cards": "A signal card summarises one column of the signals grid"; "How a signal is measured": three figures | **Web report**, Signals lens, the **Sentiment signals** section. Two adjacent cards from the real pipeline output, ideally one negative and one positive, each showing the chip (a sentiment word, with its finding flag prefix such as Problem or Win), the three metrics (Concentration, Agreement, Intensity, in the UI as "Conc."/"Agree."/"Intensity" or the full labels at this width), the voices count ("N voices"), evidence participant badges and a quote or two. Nothing expanded, no heatmap panel open, no hover tooltip. **Risk:** a 3-session study may only produce emerging or moderate signals and few "voices"; show what the data gives, never edit it. If no card reaches a flag, say so at freeze time and add a fourth session to the study rather than faking one. Pointer parked. | Two cards, side by side or stacked, from heading "Sentiment signals" down; exclude sidebar and the heatmap. | web | The card combines four figures plus a chip; the page spends three bullets on it. |

**No screenshot: words suffice**
- Sentiment table (7 rows): the table is the reference and each word is plain.
- Framework signals (Norman "Discoverability" card): same card, different chip; words give the example. Depends on frozen AutoCode.
- Finding flags: a chip prefix on the same card; the page's sentence explains it.
- Intensity dots on a quote card, the heatmap (`m`): not documented on the page; do not introduce them here.

---

### how-it-works

**Purpose:** the vocabulary of the report: sessions, participants and roles, quotes, sections and themes.

| id | Supports | State | Crop | Engine | Why |
|---|---|---|---|---|---|
| (none) | | | | | |

**No screenshot: words suffice.** It is a glossary page, and every structure it names is already pictured where it matters (badges and codes in `read-transcripts-sessions-grid`, themes and sections in the Quotes lens heroes elsewhere). The one control it mentions, the macOS **Anonymise** switch in the Export popover, is shown in `export-quotes-popover-mac`, which this page can cite by id (pages cite ids, never file names; reuse is free).

---

### share-report

**Purpose:** create the single-file HTML report and decide whether participant names go in it.

Posture: `::: shared`. Chrome forks: the browser has an Export dialog, the Mac app has a popover switch plus a system save panel.

| id | Supports | App state to photograph | Crop | Engine | Why it earns a shot |
|---|---|---|---|---|---|
| `share-report-export-dialog` | "Remove participant names": "The export dialog has an option, **Remove participant names from labels**. It is **off by default**" | **Web report** (browser), the Export report dialog: heading "Export report", subtitle ("Creates a standalone report that anyone can open in a browser…"), **Language:** selector at English, the checkbox **unchecked** with its hint ("Strips participant names… Names spoken inside quotes are NOT removed."), Cancel and Export buttons. Opened from the toolbar Export menu, **Export Report...**. Pointer parked; no checkbox hover. Fully web-openable. | The dialog only; exclude backdrop. | web | The default (off) and the hint are the privacy-relevant facts; a hero shot of a whole dialog is rung 3's legitimate use. |

For the Mac side of the same sentence cite `export-quotes-popover-mac` (Anonymise switch in the Export popover, off). The macOS save panel that follows is a system NSSavePanel with an accessory checkbox: it is OS chrome, it needs a signed-in GUI session and says nothing the words do not, so no shot.

**No screenshot: words suffice**
- "Create the file" (Export → Export Report): one menu path.
- What the recipient sees: the exported file is the report with controls removed. Absence of controls cannot be photographed and `standalone-report.png`/`offline-report.png` already exist elsewhere.
- "What it does not do": a limit, not a screen.

---

### export-quotes

**Purpose:** copy quotes as text or save them as a spreadsheet, and which quotes and names are included.

Posture: `::: shared`. **Chrome forks** (D2): the web Export button is an icon-only download tray with a dropdown; the Mac Export button is the share glyph with a popover. Two pictures, never one glyph.

| id | Supports | App state to photograph | Crop | Engine | Why it earns a shot |
|---|---|---|---|---|---|
| `export-quotes-menu-web` | "On the Quotes page, the **Export** menu offers two ways"; "Which quotes are exported" | **Web report**, Quotes lens, Export dropdown open. State to seed first: **2 quotes selected** and **3 starred** (hidden quotes: at least one, to prove it is not counted), so the scope rows read, for example, `All (N)`, `Selected (2)`, `Starred (3)` under each action. Rows, as built: **Copy Quotes** (group label, hint "Paste into Miro, Excel, or Google Sheets"), **Save as Spreadsheet**, **Extract Video Clips…** with the checkbox "Burn subtitles into the video (for slides)", then **Export Report...** and **Send to Miro…**. Opened by click on the Export button; pointer moved off so no row shows hover. Focus ring on first row only if opening by click focuses it (accept either; note it in the manifest). | The open menu plus the button that opened it. | web | Shows the whole menu and, importantly, the All/Selected/Starred scope rows, which the page's "Which quotes are exported" section describes but never names (see docs notes below). |
| `export-quotes-popover-mac` | same, macOS app; plus how-it-works and share-report (Anonymise) | **Mac window**, Quotes lens, a selection and some starred quotes present (so the Copy Quotes row is the **scope disclosure**), Export popover open: **Anonymise** switch at top, **off**, with hint "Remove participant names"; **Export Report…** (hint "Self contained HTML"); **Copy Quotes** disclosure **expanded** to `All (N)`, `Selected (2)`, `Starred (3)`; **Save as Spreadsheet…** (hint "Rich — 11 columns for sorting and analysis"); **Extract Video Clips…** with "Burn Subtitles into Clips" checkbox; **Send to Miro…** below a divider. Open by clicking the toolbar's Export (share) button; pointer parked outside the popover. A popover is native, so the web engine cannot produce it. | The Export button and the popover. | native | Native chrome with a different metaphor from the web (D2); also the only picture of the **Anonymise** switch, which three pages cite. |

**No screenshot: words suffice**
- The 11-column list: already a one-line list; a spreadsheet picture would be Excel/Numbers (third-party UI) or a CSV in a text editor.
- Copy to the clipboard / "tab-separated": what lands on the pasteboard is invisible.
- Names and codes: logic, covered by the Anonymise switch in `export-quotes-popover-mac`.

---

### export-clips

**Purpose:** cut video clips for starred or featured quotes, with requirements, naming and the privacy warning.

Posture: `::: shared`. Same chrome fork as export-quotes.

| id | Supports | App state to photograph | Crop | Engine | Why it earns a shot |
|---|---|---|---|---|---|
| `export-clips-menu-web` | "Extract clips": "choose **Export → Extract Video Clips**"; "If nothing is starred or featured, there is nothing to extract" | A **crop of the `export-quotes-menu-web` scene** (same open menu, same seeded selection and stars), not a new capture: the **Extract Video Clips…** group alone: group label, the "Burn subtitles into the video (for slides)" checkbox, and the three scope rows with their counts. The picture also lets the reader see a disabled scope row when its count is zero (arrange `Selected (0)` in this crop's scene variant if you want that: one more catalogue field, not a new engine). | The clips group only: group label down to the last scope row. | web | A tight crop of the one group this page is about; the Mac popover version (`export-quotes-popover-mac`) can be cited for the macOS fork. |

**No screenshot: words suffice**
- Clip progress and done states ("Extracting clips… (3 of 7)", "7 clips ready", "Show in folder"): **hard** (needs a real cut in flight, ffmpeg and synthetic video), and the page does not quote them.
- "FFmpeg not found / Install it to extract clips": an error state; the page already names the failure and the fix. If wanted, produce it by running the scene with `PATH` lacking ffmpeg, but it is a banner of two sentences.
- Clip names in Finder: Finder is OS chrome and the names are in the page text.
- The warning box: text only.

---

### send-to-miro

**Purpose:** the token route for pushing quotes to a new Miro board as stickies, with its limits and failure messages.

Posture: `::: shared` (native panel in the Mac app, web panel in the browser) with a `::: fork` for the open path. **Third-party rule:** every Miro console step (apps page, Create new app, Permissions, Install app and get OAuth token) is described in words only; none of it is pictured.

| id | Supports | App state to photograph | Crop | Engine | Why it earns a shot |
|---|---|---|---|---|---|
| `send-to-miro-board-form-web` | "Create the board": "**Board name**, **Colour stickies by**, **Link quotes to clips**"; the info box about checking account and team | **Web report**, Send to Miro panel, **Developer access token** tab, **connected** state: "Connected ✓", the account and team named in the header, **Board name:** (placeholder "Defaults to the project name"), **Sticky colours:** at Sentiment, **Link quotes to clips** unchecked, the line "Creates a new board in {team}.", the upload notice ("Uploads all quotes in this project to Miro. Hidden quotes are excluded."), Create board and Disconnect. **Hard (stub):** a connected state needs a live Miro token and a status call to Miro. Use the driver's `page.route` to answer `GET /api/projects/{id}/miro/status` with a connected payload and a fictional account and team (for example team "Opholdsstue Research"); no token, no network, no real Miro identity. Pointer parked. | The panel dialog, whole. | web | The account and team header is the safety fact in the info box (wrong workspace); a labelled form of five controls is cheaper to see than read. |

**Deferred:** `send-to-miro-board-form-mac` (native `MiroSheet` of the same state). It needs the same stub on the Mac's serve side and a guest session; the sheet's fields are the same, so the web shot stands for both until the native engine exists. The page's alt text must say "in your browser".

**No screenshot: words suffice**
- Before you start, scopes, creating the Miro app and the token: third-party consoles, never depicted.
- Connect (paste token, Connect): a field and a button; and a real token must never appear in an image.
- Mac "Export → Send to Miro…" path: `export-quotes-popover-mac` shows the row.
- "Board ready" / Open in Miro: one line of text.
- The error table: five messages the page already quotes. "Export pauses, then resumes" and "Miro export failed" with a partial board link are **hard** (rate-limit and mid-build failure, both need a Miro behind them).

---

### miro-app

**Purpose:** the no-token route: add the Bristlenose app to Miro once, hand a board file to it, and draw the board.

Posture: `::: shared`. The four numbered shots are Miro's UI, which the owner allowed as the one third-party depiction, unaltered.

#### Existing shots (not re-defined)

Files in the website repo's `assets/shots/`, all dated 30 Nov 2026.

| file | What it is | Third party? | Still right? |
|---|---|---|---|
| `miro-app-tools-button.png` (568×122) | Miro's left-toolbar **+** with its "Tools, Media and Integrations" tooltip | Yes, Miro's UI | Looks right and matches the page's step 1. Cannot be verified against live Miro from here; recheck at each release (Miro redesigns without notice). |
| `miro-app-tools-panel.png` (932×640) | Miro's Tools panel: "Search tools…", Tools/Marketplace tabs, Formats list | Yes | Looks right and matches step 2. Same caveat. Note the visible tool list (Prototype, Diagram, Table) is Miro's content and may change. |
| `miro-app-find.png` (940×412) | Search "Bri" showing **Bristlenose** with the fish mark | Miro's panel, our app's name and icon | Looks right. The icon is the current fish (icons were moved to "the v1 fish" on 5 Dec), so it is on the right side of that change. |
| `miro-app-panel.png` (762×800) | The Bristlenose panel inside Miro | Miro's panel chrome around **our** app | **Stale.** It shows heading "Bristlenose" with no fish mark, the text "Choose the board file you downloaded from Bristlenose…", only "Choose a board file, drop it here, or paste it", and the footer "Bristlenose turns interview recordings into a research report. bristlenose.app". The current `miro-app/src/app.html` has the fish beside **Build a research board**, "Paste the board data you copied in Bristlenose, or choose the board file you downloaded…", a **Click here, then paste** area (added 9 Nov, a paste area that holds focus) and the footer "Bristlenose.app: a tool for user-research interview analysis". The image's alt text (`…drop it here, or paste it`) also no longer matches. Retake it in real Miro (manual, unaltered) after the next app change, and update the alt. |

#### New shot

| id | Supports | App state to photograph | Crop | Engine | Why it earns a shot |
|---|---|---|---|---|---|
| `miro-app-export-tab` | "Get the board out of Bristlenose": "choose how the long quotes and stickies should look … then either: **Copy board data** … or **Download board file**" and "Add Bristlenose to Miro (once)" | **Web report**, Send to Miro panel, **Miro app** tab (the panel heading is "Send quotes to Miro board stickies"). Visible: tabs **Miro app** / Developer access token, the **Break long quotes into multiple sticky notes** checkbox, **Sticky shape:** Rectangle / Square radios, a rule, then the stacked steps **Once:** Add Bristlenose to Miro ↗, **either:** Copy board data, **or:** Download board file, **then:** the "open the Bristlenose Miro app from Tools…" line, and **Done**. Opens in the browser with no stub: this tab works offline of Miro. Pointer parked. | The panel, whole. | web | The page describes a five-step form (Once / either / or / then) across three sections; a picture of the actual stack shows the order. The page's wording matches the UI labels ("Copy board data", "Download board file"). |

**Deferred (manual, real Miro, owner-allowed third-party shot, unaltered):** `miro-app-result-board`, the finished board drawn from the Opholdsstue file: frames per section and theme, a heading sticky for each, stickies attributed `— P1 · 2:12`. It would show the outcome the page only describes ("a frame per section and theme with a heading sticky for each"). Needs a real Miro account, a real board and a manual capture, and the board would carry Opholdsstue data only. Low priority; the page works without it.

**No screenshot: words suffice**
- "Add Bristlenose to Miro (once)": the Miro authorisation screens (pick team, **Add & allow**, **Send request**) are third-party UI. Describe, never depict.
- "If something goes wrong": a table of messages from our own panel; the first three are Miro-side or file-side failures that need a live Miro to produce.
- Admin approval info box: words only.

---

### academic-sources

**Purpose:** the full reference list (emotion science, UX research, trust, heuristics, cognitive psychology, methods, affective computing).

| id | Supports | State | Crop | Engine | Why |
|---|---|---|---|---|---|
| (none) | | | | | |

**No screenshot: words suffice.** A bibliography. Nothing in the product is described.

---

### research-foundations

**Purpose:** the short statement of which research each part of Bristlenose draws on.

| id | Supports | State | Crop | Engine | Why |
|---|---|---|---|---|---|
| (none) | | | | | |

**No screenshot: words suffice.** Prose on provenance; nothing visual to show.

---

### Catalogue (ids, engine, theme) for `shots.yaml`

| id | engine | consumers |
|---|---|---|
| `read-transcripts-sessions-grid` | web | read-transcripts |
| `read-transcripts-transcript` | web | read-transcripts |
| `read-transcripts-switch-session-popover` | native | read-transcripts |
| `use-codebooks-tag-picker` | web | use-codebooks |
| `use-codebooks-left-panel` | web | use-codebooks, tag-for-meaning (optional cite) |
| `use-codebooks-browse` | web | use-codebooks |
| `use-codebooks-autocode-review` | web | use-codebooks |
| `signals-cards` | web | signals |
| `share-report-export-dialog` | web | share-report |
| `export-quotes-menu-web` | web | export-quotes |
| `export-quotes-popover-mac` | native | export-quotes, share-report, how-it-works |
| `export-clips-menu-web` | web (crop of the `export-quotes-menu-web` scene) | export-clips |
| `send-to-miro-board-form-web` | web (needs a `miro/status` route stub) | send-to-miro |
| `miro-app-export-tab` | web | miro-app |
| *deferred:* `read-transcripts-follow-along`, `send-to-miro-board-form-mac`, `miro-app-result-board` | web (hard) / native / manual real Miro | read-transcripts, send-to-miro, miro-app |

### Freeze requirements the Opholdsstue study must meet for this batch

1. Session 2 includes an observer (`o1`); at least one session has a derived user journey and at least one has none (or accept all three).
2. Synthetic video and thumbnails for all three sessions (step 1.1b) for the grid.
3. At least one manual tag, Norman's codebook installed and AutoCode frozen in (one paid call), a second framework installed and then switched off, and a partial review so some proposals are accepted and some pending.
4. At least 2 starred quotes, a selectable set, and one hidden quote.
5. Enough participants and sentiment spread that at least one signal card carries a flag. If three sessions cannot, add a session rather than editing output.
6. People data: display names for p1 to p3 (suggested Mette, Jonas, Ida if the study has none), nothing from the real source study, covered by the deny-list.
7. A driver that can stub `GET /api/projects/{id}/miro/status` for the one Miro shot, and wait out or avoid the transcript arrival flash.

### Docs-vs-UI drift noticed while reading (fix with the shots, not shot-dependent)

- **use-codebooks:** the page says "Choose **Browse Library**". The button is **Browse Codebooks** and the view heading is "Codebook Library". The left panel groups are **Default auto-tags**, **Manual tags**, **Frameworks**; the page says "Default". The example `applied to 2 quotes in Ikea` should become Opholdsstue once the shot lands (the IKEA data is being replaced).
- **send-to-miro:** "**Colour stickies by**" is **Sticky colours:** in the UI (web and Mac).
- **export-quotes and export-clips:** the web menu has All / Selected / Starred scope rows under each action, and the Mac popover grows a scope disclosure when there is a selection or stars; neither page names them. Export clips also has "Burn subtitles into the video (for slides)" (Mac: "Burn Subtitles into Clips"), undocumented.
- **miro-app:** the `miro-app-panel.png` alt text and image are stale (see above).
- **read-transcripts:** code has a transcript timeline and gutter (`TranscriptTimeline`, `transcript-gutter.css`) and a Sessions-lens timeline toggle that the page does not mention; check their flags before freezing the scene so a screenshot does not show an undocumented feature.
