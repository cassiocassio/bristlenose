---
status: slices 1-5 built (18 Dec 2026) and shipped in 0.50.0 (20 Dec 2026)
last-trued: 2026-12-22
trued-against: HEAD@main on 2026-12-22
---

_Trued 22 Dec 2026: slices 1-5 shipped in 0.50.0; the parent spec's location is stated plainly; the as-built resolution order is added; slice 3's carrier text corrected; owner decisions 1, 2 and 4 marked as built; `1204c6d96` and `56add1da5` recorded, with the open item the second left._

# User preferences: where a researcher-wide choice lives

_Plan for researcher-wide preferences that the server resolves, with Anonymise as the
first and only tenant (`design-anonymise-global.md`, which is not in `docs/` on `main`: it
exists only on the remote branch `origin/claude/gracious-fermi-6ou94j`).
Made 18 Dec 2026 from three passes: a Claude draft, a Codex plan written blind on
gpt-6-astra, and a Fable review of the draft; William of Ockham ruled on the merge.
Every claim below was checked against `main` on that date._

## Two classes of preference, kept apart

| | Viewer preferences (exist) | Policy preferences (this plan) |
|---|---|---|
| Examples | zoom, panel widths, Display menu, focus mode | Anonymise |
| Read by | the SPA, in the page | the **server**, at export and MCP call time |
| Live across windows and serves | no: next load, last write wins (`nativePrefs.ts:14`) | **yes** (ruling 1) |
| Browser store | `localStorage` | a file the serve owns |
| Mac store | `localStorage` mirrored to UserDefaults (R89, `report-prefs-contract.json`) | UserDefaults, carried to each serve |

Anonymise never joins `MIRRORED_PREF_KEYS`.

## Storage

**Mac: UserDefaults is the truth.** The key `mcpAnonymise` already holds the switch
(`MCPAgentsSettingsView.swift:81`, register `mac-preferences`). It is kept as the
key, with no rename and no migration. A hosted serve holds only what the host tells it,
never a file. The Mac passes the real `HOME` (`BristlenoseShared.swift:186`), so a
Debug or dev sidecar *could* reach the researcher's CLI file. A hosted serve is
detected by `_BRISTLENOSE_HOSTED_BY_DESKTOP == "1"` (`server/app.py:325`) and must
stop before the file.

**CLI and browser SPA: `user_config_dir()/preferences.json`** (`credentials.py:37`,
honours `SNAP_USER_COMMON` and `XDG_CONFIG_HOME`).
- Not the instance DB: the register lists it as `free-to-rebuild`, and it is the
  study-shaped fallback database (`db.py:33`).
- Not `.env`: it holds keys, project files can override it, and its writer truncates.
- Shape: `{"version": 1, "anonymise": true}`. A missing key means no stored value.
- Read on every resolve, with no cache, so every CLI serve sees a change at once.
- Writes: re-read, merge, atomic replace (`os.replace`), mode 0600, unknown keys kept.
- R7 (`design-schema-evolution.md`): a file with a newer `version` is read for the
  keys this build knows and is **never rewritten**; a file that does not parse is
  **never saved over**, and a write to it returns an error.
- Register entry `user-preferences`: scope machine, root config, kind `setting`,
  written and read by python, `constant: bristlenose.preferences:PREFERENCES_VERSION`.

The two channel stores do not sync: a choice made in the Mac app does not change
the CLI's file, and the reverse. This is said once in the user docs.

## Resolution

> **Superseded as of 22 Dec 2026** — the numbered order below is the 18 Dec plan; the
> as-built order follows it, see `bristlenose/preferences.py:224-247`.

`resolve_anonymise(override: bool | None = None) -> bool`, in `bristlenose/preferences.py`.
It takes no app and no project, because grounding, the MCP tools and the CLI banner
have neither (`grounding.py:504`, `cli.py:2668`).

1. `override`, when given (scripts, tests).
2. `BRISTLENOSE_MCP_ANONYMISE`, when set: the Mac's carrier until slice 3, and it
   wins both ways.
3. A hosted serve stops here: `False`.
4. The file's value.
5. `False` (owner ruling; SECURITY.md).

**As built (0.50.0, `preferences.py:224-247`):**

1. `override`, when given (scripts, tests).
2. On a hosted serve, the value the Mac last pushed (`_host_anonymise`, set by
   `PUT /api/preferences`), once there has been a push.
3. `BRISTLENOSE_MCP_ANONYMISE`, when set: the Mac's cold-start carrier, and it wins
   both ways.
4. A hosted serve with neither: `False`.
5. The file: a damaged file resolves as `True`; a file with no `anonymise` key gives
   `_unseeded_on` (true only when a study's old flag said on and the seed could not be
   written); otherwise the stored value.

With no file at all, `_load()` gives an empty mapping, so the result is `_unseeded_on`,
normally `False`.

What agents see is not this switch in 0.50.0: `grounding.MCP_ALWAYS_ANONYMISED = True`
(`grounding.py:508`) gives them codes whatever it says (`cf90db68e`, "anonymise: 0.50.0
agents always get codes, and the switch no longer gates access"). The switch governs
exports.

Resolve once per operation and use that value for the payload and, from slice 2, for
the line beside it.

**Seeding** happens at CLI serve startup, after import, never inside the resolver
(so reads never write):
- If the file has no `anonymise` key and the study's `projects.mcp_anonymise` is
  true, write `true`, and log it once at INFO.
- Only `true` is ever seeded. A study with the flag off writes nothing, so a later
  flagged study can still seed. Once the key is stored, it wins.
- A hosted serve never seeds: the env var is always set there
  (`BristlenoseShared.swift:413`), and the Mac has ignored the project flag since
  1 Aug 2026.
- The column stays in place; nothing new writes it.

## Slices

1. **Server.** `preferences.py`, the file, the resolver, the startup seed, the
   agent switch merged, the register entry, and the banner. Export routes keep
   their `False` defaults (see Owner decisions 1). The Mac is unchanged.
2. **SPA and route defaults, together.** Export routes go to `anonymise=None` (=
   preference), resolved in each route, never as an `export_core` default, so
   Screens (`screens_export.py:71`) and Miro (`miro_export.py:172`) stay
   untouched (ruling 6). This covers quotes CSV/XLSX (`quotes_export.py:132,179`),
   HTML (`export.py:576,758`) and clips (`ClipStartRequest`, `clips_export.py:706,763`).
   Also in this slice:
   - Plain `GET/PUT /api/preferences`.
   - An `AnonymiseStore` (module state with `subscribe`, like `DisplayPrefsStore`).
   - The dropdown switch, using the Mac strings through new `common` keys in 21 locales.
   - The line helper.
   - Clipboard paths that take no anonymise argument. Whether they read from the
     cached store or revalidate at click time (`ClipboardItem(Promise)`) is decided
     here.
   - In the Mac web view, the switch posts to the bridge, not PUT.
3. **Mac push.** On a change to `mcpAnonymise`, `PUT /api/preferences` to every
   running serve, copying `setAgentScope` (`ServeManager.swift:317`, bearer, echo
   check, re-pushed on each fleet sync). This adds a module-level host value. Then
   `BRISTLENOSE_MCP_ANONYMISE` and its restart are retired. _(As built: only the restart
   was retired. The variable stays as the cold-start carrier a serve starts with,
   `preferences.py:11` and `:237`; see § Slices 2-5 as built.)_ Revisions and
   "unavailable until acknowledged" wait for evidence that they are needed.
4. **Removals** (the design doc's § Removals).
5. **Register test** of every route and bridge action that can emit names.

## Slice 1 in detail

**Built**
- `bristlenose/preferences.py`:
  - `PREFERENCES_VERSION = 1`
  - `read_preferences()`
  - `write_preference()`
  - `seed_anonymise_if_absent()`
  - `resolve_anonymise()`
- `grounding._mcp_anonymise_active` calls the resolver. This covers `names_withheld`
  (`mcp_server.py:489`), the speaker map, and the team map, which stays withheld
  (`grounding.py:580`).
- `GET /projects/{id}/agent-settings` returns the resolved value. `PUT` writes the
  global, or refuses with 409 on a hosted serve. No client calls either today.
- The CLI serve banner reads the resolver, with new copy.
- The register entry, and an autouse `delenv("BRISTLENOSE_MCP_ANONYMISE")` in
  `tests/conftest.py`. The config dir is already isolated per test at `conftest.py:416`.

**New-behaviour tests** (each fails on today's code; mutation-check each alone)
- A stored on, with no env var, means MCP sends no names: `names_withheld` is true,
  the speaker map is empty, and team names are still withheld.
- A write through study A's agent-settings is seen by study B's app.
- The seed writes true once. With the flag off, nothing is written. A stored false
  beats a project flag of true.
- A hosted serve ignores the file, even when one says on.
- A corrupt file resolves as on and is left byte-identical. A write to it errors.
- A newer `version` is read but not rewritten. Unknown keys survive a write.
- The banner reflects the stored value.
- `test_mcp_server.py:587-600` (flag on, then off) is rewritten to flip the global,
  since it pins the per-project rule this retires.

**Regression pins** (pass today, must keep passing)
- The env var wins both ways (`test_mcp_server.py:620`).
- An explicit false names.
- With no file, the result is off.
- Export routes are unchanged.
- The suites `test_export_anonymise_buckets`, `test_trust_export_absence`,
  `test_serve_quotes_export`, `test_serve_clips_export` and `test_trust_mcp_name_map`
  still pass.

**Not in slice 1:**
- `/api/preferences`
- route-default flips and `ClipStartRequest`
- the host push
- the SPA store, the switch, the line and its strings
- any Mac change
- removals
- the surface register test
- a generic preference registry, locks, revisions, change streaming, file watching

**Owed by the banner copy:** `README.md`, `man/bristlenose.1`, and the website's
`docs-src/cli.md`.

## Slices 2-5 as built (18 Dec 2026)

**Server.** The export routes (HTML report, quotes CSV and XLSX, clips) default to
`anonymise=None` and resolve in the route; an explicit value still wins. `GET/PUT
/api/preferences` (`routes/preferences.py`): the CLI's PUT writes the file; a hosted
serve's PUT records the app's push (`set_host_anonymise`), which the resolver reads
after an override and before the start-time carrier. The HTML export embeds
`anonymised`, a snapshot; `ClipStartResponse.anonymised` echoes what clips applied.

**SPA.** `AnonymiseStore` (boot read of `/api/preferences`, re-read on focus, the app's
`preferencesChanged` bridge action, the export's snapshot). Names are withheld until a
value is known, so a copy before the boot read cannot name anyone. The Export menu has
the switch (`menuitemcheckbox`, Mac strings through `common.export.anonymise` /
`anonymiseHint`); in the app's web view it posts `set-preference` to the bridge. Every
export says `common.export.namesRemoved` / `namesIncluded`: the copy toast, the clips
toast (from the server's echo), the browser spreadsheet toast, the Export Report
dialog footnote (which replaced its checkbox). The clipboard keeps the name column,
blank. _Superseded 19 Dec 2026: every SPA export now sends the value it shows (see
below); callers that send nothing, agents among them, still get the resolved value._

**Mac.** `AnonymisePreference.swift`: the popover, Settings ▸ General and MCP Agents bind
`mcpAnonymise`; a KVO observer pushes `PUT /api/preferences` to every running serve
and tells each window; every fleet sync pushes again (echo-checked, like
`setAgentScope`); an External Server is never pushed to. The env carrier stays as the
cold-start value but no longer restarts a serve. The save panel's message is the line.

**Removals.** `ExportAccessoryView` and the R74 re-fetch; the dialog checkbox and
`initialAnonymise`; Copy as CSV (menu item, bridge case, `buildCsvString`, which named
everyone always); the payload `anonymise`; the keys `common.export.savePanelMessage`
and `desktop.menu.quotes.copyAsCSV`.

**Register.** `tests/test_anonymise_surface_register.py` classifies every route that
sends quotes out (follows the preference, or carries no names) from `app.openapi()`,
and pins that no bridge action reads anonymise from its payload.

**Found by the adversarial pass and fixed.** A file in another encoding, or nested past
the recursion limit, crashed every export instead of counting as damaged. On the CLI a
`BRISTLENOSE_MCP_ANONYMISE` in the serve's environment overrode the file, so the switch
silently stayed put: both PUTs now refuse with 409 and the menu says so.

**Fixed after a blind Codex review (19 Dec 2026, F3–F6): the request decides, and
the artefact says what it got.** Before, a switch still being saved could be
overtaken by an export that left after it, and the Mac's save panel read the app's
setting rather than the file, so the line and the file could disagree.
- The SPA sends the value it shows on every export (dialog, Mac Export Report,
  spreadsheet, clips). `AnonymiseStore` numbers its changes (an epoch): a read or a
  refused write that started before a newer value never puts the older one back.
- The HTML report, CSV and XLSX answer with `X-Bristlenose-Anonymised: true|false`;
  clips already echoed `anonymised`. The Mac save panel's line is read from that
  header, and a download without it gets no line.
- Every Mac push carries a `revision` from one app-wide counter; a hosted serve
  answers an older one with 409 and keeps what it has.
- _Replaced the same day (M1, after the review of 6e3f88e74):_ an ack keyed on the
  port and a Boolean let a late or failed answer, or a restarted serve, reopen the
  gate while the serve still held Off. Now, while the app is On, no serve it pushes
  to is open to agents at all (`ServeFleet.anonymiseAllowsExposure`), shut in the
  same main-actor turn as the change (`anonymiseChanged`, the observer's whole
  body); Off opens it without waiting. The register and the badge read the same
  set.
- _Rule G, the same day (C3 + C4):_ while On, a gate opens again only on the serve's
  own word for the app's current push. A hosted serve's `/api/preferences` answers
  with the revision it holds and its instance nonce (the `mcp_instance_id` health
  reports, new on every start). The app's revision rises only when the value changes,
  from the launch time in milliseconds, so a sync re-sends the same number and the
  serve takes it again (the same number with the other value is a 409). The app keeps
  one confirmation per study (`AnonymiseAck`: instance, revision), written only from
  an answer for the current value and revision by the serve now running there; a
  failure, a refusal or a stale answer writes nothing, a restart's new nonce makes the
  old one moot, and discarding the study drops it. Between the switch and the
  answer, a shared study reads "not shared" for one round trip; a serve that cannot be
  reached keeps it shut until a sync gets through.
- _0.50.0 fallback (owner, 19 Dec 2026, option B):_ agents always get codes, whatever
  Anonymise says, decided by the serve (`grounding.MCP_ALWAYS_ANONYMISED`, the one
  policy every MCP tool and the CLI's start line read), and the Mac no longer gates
  agent access on the switch. The switch keeps governing exports. Reason: rule G
  closed the Mac's desired gate, not the serve's, and the scope PUT carries no order
  (Codex review of c2d7c55dc). The switchable path stays in the code and its tests
  (the `mcp_follows_the_switch` fixture) for the release that brings it back.
- _Also replaced the same day (C2):_ an embedded report no longer reads Anonymise
  from its serve, which can lag the app by one push: a focus re-read could hand back
  an Off the serve still held after the app moved to On. The app tells each report
  its value when the report says `ready` (the same `preferencesChanged` action a
  change sends), and the page withholds names until then. In a browser the
  preferences file is the authority, and only the latest-started read may apply.

**Fixed after a second and third Codex review (19 Dec 2026).**
- `1204c6d96` ("anonymise: two changes in one turn reach the report, and a write fences
  reads"): on the Mac, two changes in one main-actor turn coalesced into none, so a
  report stayed at Off; each write that changes the stored value now fires and delivers
  the value stored when it runs. In a browser, a read applies nothing while a write is
  out, and a write's settling bumps the epoch.
- `56add1da5` ("anonymise: the newest write owns the rollback, and a refused burst reads
  back"): rollback and the echo belong to the newest write, by a write count apart from
  the read epoch; once every write of a burst with a refusal has settled, the page reads
  the serve's value.
- **Open, from `56add1da5`:** a PUT whose body never finishes holds `writing` up for good
  and blocks reads; and ContentView's forwarding of a change to the bridge is not covered
  end to end. The commit deferred both to 0.50.1; as of 22 Dec 2026 neither was fixed in
  0.50.1 (`git log v0.50.0..v0.50.1` has no anonymise commit) or since.

**Open for the owner.**
- The exposed-serve eager restart and the restart-before-exposure (`ServeEnvStaleness`,
  `ServeFleet`) existed for Anonymise; kept, comments updated. Retire them?
- The short line drops the old hint's caveat (names spoken inside quotes stay;
  moderators keep theirs). SECURITY.md still says it.
- Under Anonymise, MCP withholds team names too, where exports keep them (slice 1
  behaviour, unchanged).
- On a hosted serve, a browser holding the bearer can PUT a value that lasts until the
  next fleet sync (20 s).

## Rejected, with reasons

- **A typed key registry** (`read`/`patch`/`seed_if_absent` over a schema). There is
  one tenant: write plain functions, and generalise at the third.
- **Mac seed candidates with presence sent separately from value.** The Mac
  ignores the project flag already, so there is nothing to seed there.
- **A cross-process lock.** Atomic replace plus a re-read covers writers who are,
  today, curl users.
- **Restart transport with exports blocked while a change is pending.** That is new
  UX (the R114 gate), and slice 1 leaves the Mac alone.

## Owner decisions

_As of 22 Dec 2026, decisions 1, 2 and 4 are built as recommended and shipped in 0.50.0;
the "Recommended" wording below is the plan's._

1. **When the route defaults flip.** _Decided, as built: slice 2 (`164f5eb86`)._ Recommended: slice 2, with the clients that
   stop sending the flag. Flipping now means an unticked toggle can produce an
   anonymised file. That fails safe, but the UI says otherwise.
2. **A corrupt or unreadable file.** _Decided, as built: `preferences.py:243-244`._ Recommended: it resolves as on, is never saved
   over, and a write errors. Only someone who chose has a file.
3. **The banner wording.** Slice 1 reuses the two shipped lines ("Anonymise for agents:
   On/Off. ...") for every case and drops the per-study sentence, so no new copy was
   written. Owner to confirm, or reword.
4. **`PUT agent-settings` on a hosted serve.** _Decided, as built: 409 (`routes/data.py:2153`)._ Recommended: 409 ("set in the app").
   The alternative is deleting the route on hosted serves.

## Limits stated plainly

- Anonymise is not an access-control boundary. On the CLI the MCP header also grants
  the report API, names included (`cli.py:2675`).
- The CLI's and the Mac's stores do not sync.
- Quote text is sent as written and may contain names (user docs, owed on the website).
