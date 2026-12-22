---
last-trued: 2026-12-22
trued-against: HEAD@main on 2026-12-22
---

_Trued 22 Dec 2026: backlog row A dated the focus-cursor commit to 12 Sep 2026, not 20 Sep._

# Manual tag management: MVP and stretch goals

_Plan, 4 Dec 2026. Nothing here is built. The owner picks; then it is built in the order below._
_Mockup: [`docs/mockups/manual-tag-management.html`](mockups/manual-tag-management.html) (generator beside it)._

## Weight

Manual tagging is a minority activity. Most researchers will never tag by hand; the route most
people want is affinity sorting in Miro or FigJam, starting from Bristlenose's themes and
sections (owner, 4 Dec 2026). So the bar is **good, not lavish**: fix what makes tidying a
codebook feel clumsy or risky, cost the rest, and lose any contest for effort with the Miro route.

## What exists today (read 4 Dec 2026)

| Candidate | Today | Where |
|---|---|---|
| Drag one tag to another group | **Built.** One `PATCH /codebook/tags/{id}` per drop | `hooks/useCodebookAuthoring.ts` `onDropTag` |
| Drag one tag onto New group | **Built.** A group `POST`, then the tag's `PATCH` | `onDropNewGroup` |
| Merge two tags | **Built, by drag only.** Drop a tag on another; a centred dialog ("…This cannot be undone.") names source and target | `onMergeDrop`, `MergeConfirm`; `POST /codebook/merge-tags` takes one source |
| Merge from the menu | **Withdrawn** 28 Jul 2026; only a comment in `MenuCommands.swift` remains | needs a target, which a single focus cannot give |
| Select a tag | **Single focus only** (`CodebookFocusStore`): one group or one tag, the chip outline `.tag-row.bn-selected .badge`. Codes ▸ Rename/Delete act on it | `contexts/CodebookFocusStore.ts`, `islands/CodebookV2.tsx` `bn:menu-action` |
| Select several | **None** | |
| Delete tag / group | **Built**, confirmation only when something is lost (quotes or pending proposals; tags in a group). A group's tags move to Uncategorised | `CodebookGroupColumn`, `routes/codebook.py` |
| Undo any codebook change | **None.** The report's one stack (`contexts/UndoStore.ts`) covers names, star, hide, quote tags and text edits, not the codebook. The server hard-deletes a tag's `quote_tags`; merge deletes the source and keeps nothing (`docs/design-undo-catalog.md` § "Where the inverse genuinely doesn't exist", which ranks this first for value) | |
| Paste several names | **None.** `TagInput` takes one name | |
| Import / export a codebook | **None for researchers.** Frameworks are Bristlenose's own YAML (`bristlenose/server/codebook/*.yaml`); "Export Codebook as YAML" is an open backlog line | |

So of the brief's MVP, single drag and single merge are done; selection, bulk, menu merge and
undo are not.

## MVP

Four pieces, in build order. Sizes: S is up to a day, M two or three days, L about a week,
each including tests and the 21-locale strings.

**1. Select several tags (M).** Finder's rules, inside the Codebook lens:
click selects one; ⌘-click adds or removes one, in any group; ⇧-click selects from the last
click to this one in reading order (group by group, top to bottom), so a range can cross groups;
Edit ▸ Select All (⌘A) selects every tag on the page; ⎋ clears (Clear Selection, the Quotes
menu's existing word). The look is the shipped chip outline on each selected chip: no new style.
`CodebookFocusStore` gains a selection set beside its focus; the native menu learns the count so
Codes ▸ Delete Code becomes Delete Codes and Merge Codes… comes alive at two or more.
Keyboard arrows are not in the MVP (the lens has none today; see stretch).

**2. Move several by drag (S).** Dragging any selected chip carries the selection. Drop on a
group card moves them there; drop on New group makes a group of them. The ghost is the shipped
badge ghost plus a count (Finder's idiom; the mockup's one new element). One gesture, one
request: a bulk `PATCH /codebook/tags {ids, group_id}` replaces the per-tag `PATCH` (frontend
rule: a bulk gesture is one write, not n).

**3. Undo for every codebook change (M).** Edit ▸ Undo / ⌘Z, on the report's one stack, labelled
per act ("Undo Delete Code", "Undo Move Codes", "Undo Merge Codes"). Two rules decide the shape:

- **Every codebook write goes on the stack, or none does.** There is one stack, so an act left
  off it makes ⌘Z skip it and undo the act before, which reverses something the researcher was
  not looking at. Create and rename are therefore in, and are trivial (their inverse is a
  rename or a delete). Eye toggles stay off, as view state (decided 22 Oct 2026).
- **The server keeps what it removed; the client holds only an id.** A delete or merge writes
  the removed rows (tag definitions, their `quote_tags` with `source` and `created_at`, pending
  proposals, any `TagPrompt`, and the merge's re-pointed and de-duplicated joins) to a
  short-lived trash table in the same transaction, and returns a `trash_id`. Undo is
  `POST /codebook/trash/{id}/restore`, which puts the rows back with their own ids; Redo is the
  gesture's own request again. Rejected: a `deleted_at` tombstone (some 20 modules read
  `TagDefinition`, and each would need a filter), and a client-side snapshot sent back on undo
  (the client would be writing coding data it holds only a copy of; `docs/design-undo-catalog.md`
  warns undo built on store state can "write a fiction back"). The stack is page-scoped, so the
  trash is pruned when serve starts.

Check while building: `PRAGMA foreign_keys=ON` is set and `ProposedTag.tag_definition_id` has no
`ondelete`, yet `delete_tag` removes only `quote_tags`. Read, not run: whether deleting a tag that
still has proposal rows fails today needs a test before the trash is designed around it.

**4. Merge several, with the target explicit (S, after 1 and 3).** Two ways in, one dialog:
drop a selection on a tag (the drop target is the one kept), or Codes ▸ Merge Codes… with two or
more selected, where the shipped merge dialog gains a radio list of the selected tags, the
most-used one offered first. `merge-tags` takes `source_ids`. Once undo exists, the dialog's
"This cannot be undone." goes.

**MVP total: about two weeks (M + S + M + S), most of it the trash and its tests.**

### Owner decisions

1. **Delete confirmations once Undo exists.** Recommend dropping them for tag and group deletes:
   Finder does not ask before Move to Trash because ⌘Z works, and a dialog taxes every tidy to
   catch a rare slip. Cost: the stack ends with the page, so a slip noticed after a reload or a
   project switch is lost. Keep the merge dialog for drag: card (move) and tag (merge) are
   adjacent drop targets, and what a merge did is less visible than a tag vanishing. The mockup's
   control bar plays both.
2. **⇧-click across groups follows reading order.** Recommend yes; the alternative (a range never
   leaves its group) is simpler to explain but makes ⇧ do nothing useful across cards.
3. **Select All scope: the page, not the focused group.** Recommend the page, as Select All in
   Finder selects the window.

## Where it goes in the snagging waves

Two weeks is too big for one snagging week, which is a mix of small fixes. The two waves before
Christmas are low risk only (the 13 Dec build is the store candidate), and the undo adds a table
and endpoints, so none of it goes before January. Proposed (wave dates from the owner's
eight-week plan), in two halves that each ship on their own:

| Wave | Pieces | Size | Risk |
|---|---|---|---|
| 4 · Vixen (11–17 Jan) | 1 select several, 2 move by drag, 4 merge several. Confirmations stay, and merge still says it cannot be undone | 4 to 5 days | Frontend plus two bulk endpoints; no schema change |
| 5 · Comet (18–24 Jan) | 3 undo for every codebook change (the trash table); then owner decision 1 applies | about 3 days | A new table; gets a week of real use before the 1 Feb store submission |
| any, low risk | stretch 5 (paste a column) and 6 (CSV and `.qdc` export) | a day each | Read-only or additive |

Stretch 7 to 9 (imports, arrow keys) wait for a researcher to ask. If the December calls say manual
tagging matters even less than thought, keep Comet's undo (it is the safety) and let Vixen slip.

## Stretch, ranked

| # | Goal | Size | Value | Notes |
|---|---|---|---|---|
| 5 | **Paste a column as tags.** Several lines pasted into "+ tag" become that many tags in the group, one request, duplicates (case-insensitive, as `addTag`) skipped and named | S | Medium | The commonest way a hand-made codebook arrives: a column in Excel, Numbers or a Word table |
| 6 | **Export the codebook as CSV** (`Group, Tag, Quotes`) and **as REFI-QDA `.qdc`** | S + S | Medium for academics | Lets a researcher take Bristlenose's codes into NVivo, ATLAS.ti or MAXQDA. Groups become non-codable parent codes (`isCodable="false"`), which keeps the nesting in all three. Colours written as `#RRGGBB` from the group's tint |
| 7 | **Import a `.qdc`** | M | Low to medium | Two levels kept; deeper codes flattened to `Parent > Child` names in their top-level group; descriptions into `TagPrompt.definition`; colours dropped (Bristlenose colours by group). Creates codebook entries only, no `quote_tags`, so `QuoteTag.source` is untouched. The group records where it came from (file and the `.qdc`'s `origin`), per the codebook rule that an authored codebook carries its author's terms, cited: needs an origin field, not a subtitle |
| 8 | **Import a CSV** in MAXQDA's layout (`Code` column, `Group > Tag` paths) | S after 7 | Low | Rides on 7's import path |
| 9 | Arrow keys in the codebook (move the cursor, ⇧-arrow extends) | M | Low | The Quotes lens has the model (`FocusContext.selectRange`, anchor) |

**Out of this plan:** exchanging *coded data* (REFI `.qdpx`, quotes and their codings both ways;
a large, separate feature, and an import would need a third `QuoteTag.source`); hierarchy deeper
than group ▸ tag; per-tag colours and a tag description field; reordering tags within a group
(no sort order is stored); multi-selecting groups.

## Backlog gathered here (17 Dec 2026)

Every open backlog item about the usability and UX of making and managing tags by hand now lives
in this doc, so the area can be weighed at once (owner, 17 Dec 2026). The backlog keeps one line
pointing here. AutoCode, frameworks and their uninstall lifecycle stay where they are; so does tag
overload (`docs/design-tag-overload.md`), whose phase 1 is the deck-of-cards below. None of it is
in the by-Christmas DMG unless the owner pulls a piece forward (scope ruling, 16 Dec 2026).

| # | Item | What it asks | Where it stands |
|---|---|---|---|
| A | **Multi-select of codes and code groups** in the Codebook lens | A selection model, so Codes ▸ Merge Codes (withdrawn from the macOS menu 28 Jul 2026; commented out in `MenuCommands.swift`) can name a source and a target | The five single-target Codes commands went live 12 Sep 2026 through a focus cursor (`CodebookFocusStore`, `7e2159b2` "codebook: a focus cursor, and the Codes menu it makes possible"; this row said 20 Sep until 22 Dec), not a selection. Merge is the one command that still needs selection. This is MVP pieces 1 and 4 above |
| B | **Drag a tag onto a quote** to apply it | Drag a tag badge onto a quote card | Not built. Sidebar assign shipped (`docs/design-sidebar-tag-assign.md`) |
| C | **Tag from the transcript page** | Apply user tags directly in the transcript view | Not built |
| D | **Tag sidebar: AutoTags and Manual modes** | A tab-style switch at the top of the tag sidebar: tagging by hand and reaching for auto-tags are different activities (owner, 23 Nov 2026), though they share rows, filters, counts and solo. It also fixes the AutoCode overview's "34 tags" reading as the whole sidebar when hand-made tags are present | A future design iteration. Mockup and owner's go first. Open: where Sentiment lives (machine-applied, never reviewed, its own bar colours since `ee2472c52`). Mockup it grew from: `docs/mockups/tag-sidebar-autocode-histogram.html` |
| E | **Drag to reorder codebook frameworks** | Researchers order framework sections by priority, kept per project | Not built (no sort order is stored) |
| F | **Shared manual codebooks** (owner: "a total gimme", 1 Nov 2026) | (1) a codebook shared across a folder of projects, by an explicit share (copies) or subscribe (keeps in step); (2) a per-install library of manual tags, groups and whole frameworks. Subscribed tags behave like Figma symbols: a rename in one project changes it everywhere, and detaching is a conscious act | After v1. Rules: a tag's identity is its row, never its name; groups carry meaning; manual always outranks auto; colour is the default signal, the group shows on demand. A researcher's vocabulary can carry client context, so a library that leaves a project folder is sensitive data. Scope, origins and clash rules: `docs/design-tag-provenance-and-clashes.md` §3 D, §5; its in-project name-lookup fixes come first |
| G | **Manual tags after a codebook uninstall** (options left open 1 Nov 2026) | Today an uninstall keeps hand-applied tags silently under the researcher's same-named tag. Options: (1) a visible "kept from <codebook>" group; (2) one line in the uninstall sheet with the count of quotes that keep their tags; (3) a distinct look and priority for manual tags; (4) a clash helper at install, "looks like a tag you have", merge by choice; (5) the group on demand in the picker when two same-named tags are offered; (6) same-named hand and auto tags stacked like overlapping cards, click to expand | After v1; none needed for beta (the in-project loss is closed). Weigh with F and `design-tag-provenance-and-clashes.md` §3 C, D, E. Option 6 is the tag-overload deck-of-cards (`design-tag-overload.md` §2) |
| H | **Tag namespace uniqueness and an import merge strategy** | Flat namespace, clash detection, provenance (user, framework, AutoCode) | Overlaps F, G and stretch 7 (import). Provenance rules: `design-tag-provenance-and-clashes.md` |
| I | **Canonical tag colour as schema** | Persist `colour_set` / `colour_index` on `TagDefinition` so a colour survives reordering, and drop the client-side colour computation | Not built. "Per-tag colours" is out of this plan's scope above; this is about keeping the group's colour stable, not choosing one per tag |

## What the academic packages exchange

The REFI-QDA standard has two formats: Codebook Exchange (`.qdc`, launched March 2018) and
Project Exchange (`.qdpx`, March 2019) ([launch post](https://mediasuite-acc.rdlabs.beeldengeluid.nl/blog/2019/03/19/refi-qda-exchangeformat-launch)).
A `.qdc` is XML (`urn:QDA-XML:codebook:1.0`): `<CodeBook origin>` holds `<Codes>`, each `<Code>`
with `guid`, `name`, `isCodable`, an optional `#RRGGBB` `color`, an optional plain-text
`<Description>` and nested `<Code>`s to any depth, plus optional flat `<Sets>` of member codes
([schema](https://openqda.github.io/refi-tools/docs/schemas/codebook/v1.0/Codebook.xsd)).
REFI lists import and export in ATLAS.ti, Dedoose, f4analyse, HyperRESEARCH, MAXQDA, NVivo,
QDA Miner, QualCoder, Quirkos and Transana, export only in Taguette, and warns that
"round-tripping has not been tested" ([REFI](https://www.qdasoftware.org/refi-qda-codebook)).
Support dates from NVivo 12.1 ([notes](https://help-nv.qsrinternational.com/12/win/v12.1.115-d3ea61/Content/about-nvivo/whats-new.htm)),
ATLAS.ti 8.2.29, April 2018 ([updates](https://atlasti.com/updates)) and MAXQDA 2018.1
([help](https://www.maxqda.com/help/report-and-export/export-and-import-refi-qda-projects)).
What is lost: NVivo maps colours to its nearest own colour and imports a `.qdc` as empty codes
([help](https://help-nv.qsrinternational.com/15/win/Content/nodes/create-theme-node-automatically.htm),
[export](https://help-nv.qsrinternational.com/14/win/Content/nodes/export-nodes.htm)); MAXQDA
advises no more than two levels of nesting between packages
([support](https://help.maxqda.com/en/support/solutions/articles/80001135550-can-i-import-nvivo-or-atlas-ti-projects-into-maxqda-)).
Outside REFI, ATLAS.ti imports an Excel code list (name, comment, then code groups; the cell
colour becomes the code colour; a `prefix:` makes a subcode)
([manual](https://manuals.atlasti.com/Win/en/manual/Codes/CodeImportExportCodeList.html)), and
MAXQDA imports `Code` and `Memo` columns with `>` or `\` paths
([help](https://www.maxqda.com/help-mx24/codes-2/importing-codes-and-code-memos-from-an-excel-table));
NVivo exports `.xlsx` and `.docx` but documents no spreadsheet import. Not verified: how
ATLAS.ti maps its code groups and folders to `<Sets>` and nesting. All sources read 4 Dec 2026.
For Bristlenose, a two-level codebook fits `.qdc` with nothing lost but per-package colour
matching, so `.qdc` is the one exchange format worth writing; CSV is the convenience.
