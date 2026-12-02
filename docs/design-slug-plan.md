# Report filenames for names in any script

_Plan, 2 Dec 2026. Status: **implemented 2 Dec 2026** (plan reviewed for
correctness, proportion and test placement; implementation reviewed and
mutation-tested). Where the code departs from the plan below, the
[implementation record](#implementation-record) at the end says how and why;
the code is the authority._

## The defect

`slugify()` (`bristlenose/utils/text.py`) keeps only `[a-z0-9-]` after an NFKD
accent strip. NFKD has no decomposition for several Latin letters and for any
non-Latin script, so:

| Project name | Slug today | Report file today |
|---|---|---|
| `Ærø/Øresund: fase 1` | `rresund-fase-1` | `bristlenose-rresund-fase-1-report.html` |
| `日本語の調査` | `` | `bristlenose--report.html` |
| `Русский` | `` | `bristlenose--report.html` |
| `עברית` | `` | `bristlenose--report.html` |
| `🏠🛋️` | `` | `bristlenose--report.html` |

The project name is in the report filename "so multiple reports in Downloads
are distinguishable" (root `CLAUDE.md`). For every study named in Japanese,
Russian, Hebrew, Greek, Arabic, Hindi, Korean, Chinese or emoji, the files all
get one name; Danish, Norwegian, Icelandic and Polish names are mangled.
Measured by running the helpers, 2 Dec 2026.

## Not the rename problem

The sidebar / folder / report name divergence is about **which name** is used.
This plan is about **how a name becomes a report filename**, whatever name it is
given. It changes no name and decides nothing about rename.

## Policies by reader, not one output everywhere

| Reader | Policy | `Café Study` → |
|---|---|---|
| A person in Finder or Downloads: Export HTML, CSV/XLSX, video clips (`clip_manifest.py:150`), FigJam JSON | `safe_filename`: case, spaces, any script | `Café Study` |
| A web server or tool: screen-shot export names (`shots.py:94`) | `slugify`, ASCII on purpose | `cafe-study` |
| The report file in the output folder | `slugify` today; `project_slug` after this plan | `cafe-study` |

These need not agree. Identical output matters only at a **join**, where one
site names a file and another rebuilds the name to find it. Every reader of
report files globs (`pipeline.py:1280`, `status.py:188`, `server/app.py:1319`);
the sealed renderer's back-links rebuild the name (a real join); the transcript
route rebuilds it into a field nothing reads (see 3).

## The change

### 1. A standalone `project_slug(name)` in `utils/text.py`; `slugify` unchanged

A flag on the shared `slugify` would force mode-specific rules and properties
onto `shots.py`, which wants ASCII. So the project gets its own function and
`slugify` and `shots.py` are untouched.

```
lower the whole NFC name (whole-string, so Greek final ς stays ς)
for each character c:
    if c is whitespace, "_" or "-":       emit "-"
    a = the [a-z0-9] characters of NFKD(c) minus combining marks
    if a:                                 emit a        # é→e, ﬁ→fi, ⑴→1, ¾→34
    elif c is a letter or number (L*, N*): emit c
    elif c is a mark (M*) and the last emitted character is non-ASCII:
                                          emit c        # Devanagari, Thai signs
    else:                                 drop          # punctuation, symbols,
                                                         # emoji, Cf (bidi, ZWJ)
NFC; collapse hyphens; strip end hyphens;
truncate to 50 code points and 100 UTF-8 bytes; strip end hyphens
if empty: "project-" + sha256(NFC(name))[:6]
```

- **Anything that slugs non-empty today slugs identically** wherever a
  character either maps to ASCII alphanumerics, is whitespace, or was dropped by
  both: so every existing English, French, German-without-`ß` and similar report
  keeps its filename. Only characters the old code threw away now survive
  (`ø`, `æ`, `ß`, `ł`, any non-Latin letter), so only reports whose names held
  them are renamed, which is the fix.
- Danish keeps its letters: `Ærø/Øresund: fase 1` → `ærøøresund-fase-1`. No fold
  table.
- A mark is kept only after a non-ASCII character (a base or an earlier mark), so
  a mark never starts a slug and the function is idempotent (`q` + U+0303 stays
  `q`, as today; `İ` lowers to `i` + a dot that is dropped).
- **Byte cap**: 100 bytes keeps `bristlenose-…-report.html` at ≤ 124 bytes,
  inside Linux `NAME_MAX` (255), Windows (255 UTF-16 units) and eCryptfs (~143).
  ASCII names never reach it (50 bytes).
- **Known and accepted**: truncation counts code points, so a 50-plus-character
  Devanagari or Thai name can end on a base without its vowel sign. Cosmetic, in
  a filename; written down rather than covered (no grapheme segmenter in the
  standard library).
- **Hash fallback** for a name with no letter or number (emoji only): two such
  studies still get different files.

`OutputPaths.__post_init__` (`output_paths.py:73`) calls `project_slug`.

### 2. Cleanup never deletes the report it just wrote

`remove_superseded_reports` (`pipeline.py:1278`) keeps files whose **name**
equals the new report's. With non-ASCII slugs that is no longer enough:

- On a case-insensitive volume (default APFS, NTFS), writing
  `bristlenose-οδος-report.html` over an existing `bristlenose-οδοσ-report.html`
  reuses the old file and keeps the old name. Name comparison misses, so the
  cleanup deletes the fresh report (reproduced 2 Dec 2026 on this Mac).
- On HFS+ (still common on external drives) names come back from `glob` in NFD;
  the correctness review reproduced the same deletion on an HFS+ disk image with
  `データ調査`.

Fix: skip any path that `samefile`s the report or its `.md` sibling, as well as
the name check. And widen `_REPORT_FILE_RE` from `.+` to `.*`, so the first run
after the fix removes a stale `bristlenose--report.html` (it matches only that
one extra name; reviewed safe).

### 3. The transcript route's `report_filename`: delete it

`routes/transcript.py:422` rebuilds the report name with its own regex
(`café` → `caf`, while the file is `cafe`), from the database name rather than
`metadata.json`. **Nothing reads the field**: it appears only in
`frontend/src/utils/types.ts:335` and a fixture in `TranscriptPage.test.tsx:20`
(no SPA component, Swift, e2e or MCP use). Delete the field, the type member and
the fixture line. That removes the wrong formula rather than fixing it.

### 4. The sealed renderer's back-links: swap the call

`transcript_pages.py:210` and `standalone_pages.py:44, :184` call
`slugify(project_name)` to rebuild the report name, a real join that would
break when `OutputPaths` changes. Swap each to `project_slug`. One-word
data-integrity change; no refactor of a frozen file.

### 5. Left alone

- `projects.slug` (`importer.py:487, :506`): nothing reads it.
- `slugify` and `shots.py`.
- `output_paths.py:244` `session_to_report()`: a dead copy of the filename
  template with no caller. Delete in passing only if the diff is touching the
  file anyway.

### 6. Docs

- Root `CLAUDE.md`, Output directory structure, and the `output_paths.py`
  docstring: report filenames use `project_slug()`, which keeps letters in any
  script.
- Release-note candidate in `TODO.md` (a fix, so a patch): **Reports named in
  Japanese, Russian, Hebrew, Danish and other scripts got a mangled or empty
  file name.** They now keep the project's name.

## Tests

- `tests/test_text_utils.py` (no slug tests there today), one row per behaviour
  class: CJK `日本語の調査`, a combining-mark script `हिन्दी अध्ययन`, Hangul
  `한국어 조사`, mixed `Москва café`, emoji `👩‍👩‍👧 family` → `family`, Danish
  `Ærø/Øresund: fase 1`, Greek final sigma `ΟΔΟΣ` → `οδος`. Today's examples
  (`Rock Climbing`, `My Project (2026)`, `café`) unchanged.
- `tests/test_properties_time_text.py`: for `project_slug`, never empty; no `/`,
  `.`, `Cf` or control; idempotent; shorter caps give a prefix; ≤ 100 bytes;
  with `@example` pins for the mark cases. "Non-empty ASCII slug today ⇒ same
  output" as a property over ASCII-only input. Existing `slugify` properties
  untouched.
- Collision: two different emoji-only names differ; NFC and NFD of one name
  give one slug.
- `OutputPaths(Path("/x"), "日本語の調査").html_report.name ==
  "bristlenose-日本語の調査-report.html"`.
- `remove_superseded_reports` (no direct test today), real folder: removes
  `bristlenose--report.html`; keeps the pair just written; keeps
  `bristlenose-notes.html`; keeps the new report when an old name differing
  only by case is on disk (the `οδοσ`/`οδος` case; on a case-sensitive volume
  the test asserts the old one is removed instead).
- One real-path test, `tests/test_cli_project_paths.py` style: a Japanese
  project name writes its report under the new name, and a re-run over a folder
  holding `bristlenose--report.html` leaves exactly one report file.
- Transcript API: the response no longer carries `report_filename` (and the
  vitest fixture no longer sets it).
- Mutation pass per root `CLAUDE.md`, each mutant asserted to have landed:
  `project_slug` reverted to `slugify`; the mark rule removed; the byte cap
  removed; the hash fallback removed; the `samefile` guard removed; the regex
  back to `.+`.

## Out of scope

- **Which name** the report, sidebar and folder carry, and rename.
- **Heading anchors** `section-…` / `theme-…` (`report.py`, `dashboard.py`,
  alembic `004`): parsed back by the SPA (`signalDedup.ts`), owned by
  `heading_names.py`, frozen in a migration.
- `screen_text/address.py`, the `scripts/sync*100days*` title keys, `csf.ts`,
  `scripts/scrape-apple-corpus.py`: normalisers and match keys.
- `safe_filename`'s length cut by code point and its kept bidi controls.

## Review record

- **Correctness** (code-review agent, prototype fuzzed 30k examples per mode):
  found the self-deleting cleanup (now §2), punctuation leaking through the ASCII
  step (`／`→`/`, `…`→`...`; now "only `[a-z0-9]`" in §1), the over-strong
  "Latin identical" claim (narrowed), Greek final sigma (whole-string lower),
  eCryptfs's ~143-byte limit (byte cap), and that `report_filename` has no
  reader (§3). Confirmed every cited line and that no Swift, TS, e2e, man page
  or README code reads a report name back.
- **Proportion** (Ockham): a flag on `slugify` was the wrong abstraction
  (standalone function now); cut the fold table (script-keeping makes it
  unnecessary), the truncation back-off and the (a)/(b) debate; keep the hash
  fallback and the regex.
- **Test placement** (Bach): one row per behaviour class, not per script; add
  the collision, byte-length, on-disk and legacy-state cases; `remove_superseded_reports`
  gets its first direct test, negatives included.
- **Decision**: option B (`safe_filename` for the report file) rejected: it
  renames almost every existing report, puts spaces in a CLI filename, and makes
  the case-insensitive deletion in §2 more likely.

## Implementation record

_2 Dec 2026, Claude Opus 5.5, on `main`. Code: `project_slug` and
`_INVISIBLE_IN_A_NAME` in `bristlenose/utils/text.py`; `_same_file`,
`remove_superseded_reports` and `_REPORT_FILE_RE` in `bristlenose/pipeline.py`.
Tests: `tests/test_report_filenames.py`, the `project_slug` properties in
`tests/test_properties_time_text.py`, `test_no_report_filename` in
`tests/test_serve_transcript_api.py`._

Built as §1–§6 say, with these departures. Each came from the implementation
review or the mutation pass:

- **The ASCII form is made exactly as `slugify()` makes it**: lowered *after*
  NFKD, with whitespace and `_` in the decomposition becoming a hyphen. The plan's
  "the `[a-z0-9]` characters of NFKD(c)" lowered first and dropped the rest, which
  renamed reports the plan promised to keep: `Acme™ Study` (`acmetm-study`
  became `acme-study`; `™` decomposes to capitals) and `0¯0` (`0-0` became `00`;
  `¯` decomposes to a space). Hypothesis found the second.
- **A mark belongs to the character just before it in the name**, not to the
  last character emitted. Under the plan's rule the U+FE0F after a dropped emoji
  stuck to the letter before it (`日本🏳️` gave `日本` plus an invisible selector,
  a different filename that looks the same).
- **Characters drawn as nothing are dropped**: variation selectors, the
  combining grapheme joiner and the Hangul fillers (`_INVISIBLE_IN_A_NAME`).
  They pass the letter-and-mark rule.
- **`_same_file` fails toward keeping.** Only "not there" counts as a different
  file; any other `OSError` (a transient stat failure on an SMB share) counts as
  the same file, so the fresh report is kept. A stale file left behind is cheap.
- **The hash fallback is not cut to a cap shorter than itself** (14 characters).
  Only tests pass a cap; production uses 50.
- `session_to_report()` was deleted (§5 allowed it, since the file was touched).

**Verification.**

- **Tests.** 49 tests in the two slug files. A 40,000-example fuzz of
  idempotence, and of "an all-ASCII answer equals `slugify`'s".
- **Mutation pass.** Twelve mutants, each landed and reverted by position, every
  one killed:
  - `OutputPaths` back to `slugify`
  - marks never kept
  - the last-emitted mark rule
  - no byte cap
  - no fallback
  - no lowering after NFKD
  - no whitespace mapping
  - no invisible set
  - per-character lowering
  - no `samefile` guard
  - the regex back to `.+`
  - stat errors deleting

  Two mutants first survived, and each got a test row: the mark rule and the
  invisible set.
- **Hard link changed to a symlink.** The review showed the hard-link version of
  `test_a_report_reached_by_another_name_is_not_removed` passed without the
  guard, so it is now a symlink.
- **Other checks.** vitest `TranscriptPage.test.tsx` 77 passed, `tsc --noEmit`
  clean, ruff and mypy clean.

**Not verified.**

- An HFS+ volume: the decomposed-name case is reasoned and was reproduced by the
  plan review, but there is no test on such a volume here.
- Windows: the symlink test skips where symlinks are refused.
