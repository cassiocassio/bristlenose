#!/usr/bin/env python3
"""Bidirectional sync between 100days.md and the GitHub Projects board.

Default mode (no args): sync both directions —
  1. Board → doc: strike through Done items, un-strike un-Done items
  2. Doc → board: create cards for new items
  3. Doc → board: backfill Sprint field on existing cards from [SN] tags

mark-done mode: move specific items to Done on the board and strike through in the doc.

Usage:
    python scripts/sync_100days.py                          # dry-run both directions
    python scripts/sync_100days.py --apply                  # apply both directions
    python scripts/sync_100days.py mark-done "Item title"   # dry-run mark-done
    python scripts/sync_100days.py mark-done --apply "X"    # apply mark-done
"""

import difflib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # so the sibling module imports however this is run
import wave_io  # noqa: E402 - the one safe way to write 100days.md (scripts/wave_io.py)

PROJECT_ID = "PVT_kwHOAEYXlM4BORbY"
STATUS_FIELD_ID = "PVTSSF_lAHOAEYXlM4BORbYzg9Becg"
FILE = "docs/private/100days.md"

# Map ## heading numbers to Kind option names on the board
KIND_MAP = {
    "1": "1. Missing",
    "2": "2. Broken",
    "3": "3. Embarrassing",
    "4": "4. Value",
    "5": "5. Blocking",
    "6": "6. Risk",
    "7": "7. Halo",
    "8": "8. Quality of Life",
    "9": "9. Technical Debt",
    "10": "10. Documentation",
    "11": "11. Operations",
    "12": "12. Legal/Compliance",
    "13": "13. Go-to-Market",
    "14": "14. Accessibility",
    "15": "15. Performance",
}

# Categories that reach the board as ONE card instead of one per bullet.
#
# §15 was added to the doc after KIND_MAP was written (14 Apr 2026) and stopped
# at 14, so `KIND_MAP.get("15")` returned None, `current_kind is None` skipped
# the section, and all 39 of its bullets were invisible to the board — silently,
# and including sprint-tagged ones. Mapping it alone would have swung the other
# way and created 39 cards in one sync.
#
# The card is a POINTER, never a summary. `sync_new_to_board` only ever creates
# a card; nothing updates a body afterwards (`body:` appears once in this file,
# inside addProjectV2DraftIssue). So a count or an item list written here would
# be a number nothing recomputes — this repo's most reliable way to grow a lie.
ROLLUP_CATEGORIES = {
    "15": "Performance backlog (§15)",
}

ROLLUP_BODY = (
    "One card for a whole section of the planning doc, by design. The items live "
    "under this section in the doc and are worked from there. This body carries no "
    "count and no list on purpose: a card body is written once at creation and "
    "never updated, so anything summarised here would go stale with nothing to "
    "report it."
)


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def normalize(text: str) -> str:
    """Normalize text for fuzzy matching: lowercase, strip punctuation, collapse whitespace."""
    text = text.lower().strip()
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("~~", "")
    text = re.sub(r"[^a-z0-9\s]", "", text)
    return re.sub(r"\s+", " ", text)


def escape_graphql(text: str) -> str:
    """Escape a string for embedding in a GraphQL query."""
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


# ---------------------------------------------------------------------------
# Markdown parsing
# ---------------------------------------------------------------------------

# Regex components shared by parse_doc and line-rewriting
_SPRINT_RE = r"(?:\[S(\d+)\]\s+)?"  # optional sprint tag — group captures the number
_ITEM_WITH_DESC_RE = re.compile(
    r"^\s*-\s+"
    + _SPRINT_RE
    + r"\*\*(~~)?"       # ** with optional ~~
    r"(.+?)"             # title
    r"(~~)?\*\*"         # optional ~~ then **
    r"\s*[—–-]\s*"       # em dash, en dash, or hyphen separator
    r"(.*)"              # description
)
# A wave marker (scripts/wave_lib.py) may end an item's first line: ` ⚑w3`, ` ⚑w3›`, ` ⚑w3✓`. It is not part of the
# title or the description, and an item with no description must still match with one on the end.
_WAVE_MARKER_RE = re.compile(r"\s*\u2691w[0-9]{1,6}[\u203a\u2713]?\s*$")
_ITEM_NO_DESC_RE = re.compile(
    r"^\s*-\s+"
    + _SPRINT_RE
    + r"\*\*(~~)?"
    r"(.+?)"
    r"(~~)?\*\*(?:\s*\u2691w[0-9]{1,6}[\u203a\u2713]?)?\s*$"
)
_LINE_RE = re.compile(
    r"^(\s*- )"            # prefix: "- "
    r"(\[S\d+\]\s+)?"     # optional sprint tag (preserved as-is)
    r"(\*\*)"              # open bold
    r"(~~)?"               # optional strikethrough open
    r"(.+?)"               # title text
    r"(~~)?"               # optional strikethrough close
    r"(\*\*)"              # close bold
    r"(.*)"                # rest of line
    r"$"
)
_CATEGORY_RE = re.compile(r"^## (\d+)\.\s+")
_PRIORITY_RE = re.compile(r"^### (Must|Should|Could|Won't)")
_SUPPLEMENTARY_RE = re.compile(
    r"^## (Active feature branches|Items needing design|Investigations|Dependency maintenance)"
)


def _collapse_rollups(items: list[dict]) -> list[dict]:
    """Replace each rollup category's items with one pointer card.

    Takes the position of the section's first item, so board order still
    tracks the doc. Strips the internal `_category` key, leaving the item
    shape every caller already expects.
    """
    out: list[dict] = []
    rolled: set[str] = set()
    for item in items:
        category = item.pop("_category", None)
        if category not in ROLLUP_CATEGORIES:
            out.append(item)
            continue
        if category in rolled:
            continue
        rolled.add(category)
        out.append({
            "kind": KIND_MAP.get(category),
            "priority": None,
            "title": ROLLUP_CATEGORIES[category],
            "description": ROLLUP_BODY,
            "sprint": None,
        })
    return out


def parse_doc(filepath: str = FILE) -> list[dict]:
    """Parse 100days.md into structured items.

    Returns list of dicts with keys: kind, priority, title, description, sprint.
    Sprint is e.g. "Sprint 3" or None.
    """
    with open(filepath, encoding="utf-8") as f:
        lines = f.readlines()

    items: list[dict] = []
    current_kind = None
    current_priority = None
    current_category = None

    for line in lines:
        # Category heading: ## N. ...
        m = _CATEGORY_RE.match(line)
        if m:
            current_category = m.group(1)
            current_kind = KIND_MAP.get(current_category)
            current_priority = None
            continue

        # Supplementary heading
        m = _SUPPLEMENTARY_RE.match(line)
        if m:
            section = m.group(1)
            if "Active" in section:
                current_kind = "Active Branches"
            elif "design" in section.lower():
                current_kind = "Needs Design Doc"
            elif "Investigations" in section or "Dependency" in section:
                current_kind = "Investigations"
            current_category = None
            current_priority = None
            continue

        # Priority heading: ### Must / Should / Could / Won't
        m = _PRIORITY_RE.match(line)
        if m:
            current_priority = m.group(1)
            continue

        # Non-category ## heading resets context
        if line.startswith("## ") and not _CATEGORY_RE.match(line) and not _SUPPLEMENTARY_RE.match(line):
            current_kind = None
            current_category = None
            current_priority = None
            continue

        if current_kind is None:
            continue

        # Item with description
        m = _ITEM_WITH_DESC_RE.match(line)
        if m:
            sprint_num = m.group(1)
            title = m.group(3).replace("~~", "").strip()
            description = _WAVE_MARKER_RE.sub("", m.group(5)).strip()
            items.append({
                "kind": current_kind,
                "priority": current_priority,
                "title": title,
                "description": description,
                "sprint": f"Sprint {sprint_num}" if sprint_num else None,
                "_category": current_category,
            })
            continue

        # Item without description
        m = _ITEM_NO_DESC_RE.match(line)
        if m:
            sprint_num = m.group(1)
            title = m.group(3).replace("~~", "").strip()
            items.append({
                "kind": current_kind,
                "priority": current_priority,
                "title": title,
                "description": "",
                "sprint": f"Sprint {sprint_num}" if sprint_num else None,
                "_category": current_category,
            })

    return _collapse_rollups(items)


# ---------------------------------------------------------------------------
# GitHub API
# ---------------------------------------------------------------------------

def gh_graphql(query: str, retries: int = 3) -> dict:
    for attempt in range(retries):
        result = subprocess.run(
            ["gh", "api", "graphql", "-f", f"query={query}"],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            if "errors" in data:
                print(f"  GraphQL error: {data['errors']}", file=sys.stderr)
                if attempt < retries - 1:
                    time.sleep(1)
                    continue
            return data
        print(f"  gh error: {result.stderr}", file=sys.stderr)
        if attempt < retries - 1:
            time.sleep(1)
    return {"errors": ["max retries exceeded"]}


def get_all_board_items() -> list[dict]:
    """Fetch all items from the board with id, title, normalized title, status, sprint."""
    items = []
    cursor = None

    while True:
        after = f', after: "{cursor}"' if cursor else ""
        query = f'''
        {{
          node(id: "{PROJECT_ID}") {{
            ... on ProjectV2 {{
              items(first: 100{after}) {{
                pageInfo {{ hasNextPage endCursor }}
                nodes {{
                  id
                  fieldValueByName(name: "Status") {{
                    ... on ProjectV2ItemFieldSingleSelectValue {{
                      name
                    }}
                  }}
                  sprintValue: fieldValueByName(name: "Sprint") {{
                    ... on ProjectV2ItemFieldSingleSelectValue {{
                      name
                    }}
                  }}
                  content {{
                    ... on DraftIssue {{ title }}
                    ... on Issue {{ title }}
                    ... on PullRequest {{ title }}
                  }}
                }}
              }}
            }}
          }}
        }}
        '''
        result = gh_graphql(query)
        board_items = result["data"]["node"]["items"]

        for item in board_items["nodes"]:
            title = item.get("content", {}).get("title", "")
            status = item.get("fieldValueByName")
            sprint = item.get("sprintValue")
            if title:
                items.append({
                    "id": item["id"],
                    "title": title,
                    "normalized": normalize(title),
                    "status": status.get("name") if status else None,
                    "sprint": sprint.get("name") if sprint else None,
                })

        if board_items["pageInfo"]["hasNextPage"]:
            cursor = board_items["pageInfo"]["endCursor"]
        else:
            break

    return items


def get_field_options(field_name: str) -> tuple[str, dict[str, str]]:
    """Get field ID and option name→ID map for a single-select field."""
    query = f'''
    {{
      node(id: "{PROJECT_ID}") {{
        ... on ProjectV2 {{
          field(name: "{field_name}") {{
            ... on ProjectV2SingleSelectField {{
              id
              options {{ id name }}
            }}
          }}
        }}
      }}
    }}
    '''
    result = gh_graphql(query)
    field = result["data"]["node"]["field"]
    return field["id"], {o["name"]: o["id"] for o in field["options"]}


def set_field(item_id: str, field_id: str, option_id: str):
    query = f'''
    mutation {{
      updateProjectV2ItemFieldValue(input: {{
        projectId: "{PROJECT_ID}"
        itemId: "{item_id}"
        fieldId: "{field_id}"
        value: {{singleSelectOptionId: "{option_id}"}}
      }}) {{
        projectV2Item {{ id }}
      }}
    }}
    '''
    return gh_graphql(query)


# ---------------------------------------------------------------------------
# Sync operations
# ---------------------------------------------------------------------------

def sync_done_to_doc(board_items: list[dict], filepath: str = FILE, apply: bool = False) -> int:
    """Board → doc: strike through Done items, un-strike un-Done items."""
    done_normalized = {item["normalized"] for item in board_items if item["status"] == "Done"}

    def transform(text: str) -> tuple[str, int]:
        changes = 0
        new_lines = []

        for line in wave_io.lines_of(text):
            m = _LINE_RE.match(line)
            if not m:
                new_lines.append(line)
                continue

            prefix = m.group(1)
            sprint_tag = m.group(2) or ""
            had_strike = bool(m.group(4))
            title = m.group(5).replace("~~", "").strip()
            rest = m.group(8)
            eol = "\n" if line.endswith("\n") else ""      # a last line with no newline stays without one

            is_done = normalize(title) in done_normalized

            if is_done and not had_strike:
                new_lines.append(f"{prefix}{sprint_tag}**~~{title}~~**{rest}{eol}")
                changes += 1
                print(f"  + STRIKE: {title}")
            elif not is_done and had_strike:
                new_lines.append(f"{prefix}{sprint_tag}**{title}**{rest}{eol}")
                changes += 1
                print(f"  - UNSTRIKE: {title}")
            else:
                new_lines.append(line)
        return "".join(new_lines), changes

    if apply:
        # Inside the safe writer: freshly read under a lock, backed up, checked again before the swap. A change made by
        # anyone else since this script started is never written back over.
        return wave_io.rewrite(Path(filepath), transform)
    with open(filepath, encoding="utf-8") as f:
        return transform(f.read())[1]


# A line struck BY HAND: `- ~~**T**…`, `- [S1] ~~**T**…`, `- ~~[S4] **T**…`.
# The script only ever writes `**~~T~~**`, so these are human decisions, and
# `_LINE_RE` deliberately never matches them — a rewrite would un-strike a
# decision. Not matched either: `- ~~[S3]~~ **T**`, which strikes only the
# sprint tag and in this doc means DEMOTED, not done.
_HAND_STRUCK_RE = re.compile(r"^\s*-\s+(?:\[S\d+\]\s+)?~~(?:\[S\d+\]\s+)?\*\*(.+?)\*\*")


def report_hand_struck_open(board_items: list[dict], filepath: str = FILE) -> list[str]:
    """Doc → board, report only: hand-struck lines whose card is still open.

    Never moves a card. Strike syntax cannot say whether the human meant
    shipped, won't-do or superseded, so the fix is `mark-done` after a look.
    """
    open_norm = {item["normalized"] for item in board_items if item["status"] != "Done"}
    found = []
    with open(filepath, encoding="utf-8") as f:
        for line in f:
            m = _HAND_STRUCK_RE.match(line)
            if m and normalize(m.group(1)) in open_norm:
                found.append(m.group(1).replace("~~", "").strip())
    for title in found:
        print(f"  ! struck in doc, open on board: {title}")
    return found


def sync_new_to_board(
    doc_items: list[dict],
    board_items: list[dict],
    apply: bool = False,
) -> list[dict]:
    """Doc → board: create cards for items not yet on the board. Returns list of new items."""
    board_titles = {item["normalized"] for item in board_items}
    new_items = [item for item in doc_items if normalize(item["title"]) not in board_titles]

    if not new_items:
        return []

    print(f"\n  {len(new_items)} new card(s) to create:")
    board_by_norm = {item["normalized"]: item["title"] for item in board_items}
    for item in new_items:
        pri = item["priority"] or "-"
        sprint = item.get("sprint") or "-"
        print(f"    [{item['kind']}] [{pri}] [{sprint}] {item['title']}")
        # A reworded doc title looks new, so the old card is left behind open.
        # Warn, never suppress: "Phase 2d" vs "Phase 2c" is a close match and a
        # different item, and a card that silently never gets created is worse
        # than a duplicate someone can see and archive.
        near = difflib.get_close_matches(normalize(item["title"]), list(board_by_norm), 1, 0.8)
        if near:
            print(f"        possible rename of: {board_by_norm[near[0]]!r}")

    if not apply:
        return new_items

    # Fetch field options
    kind_field_id, kind_map = get_field_options("Kind")
    priority_field_id, priority_map = get_field_options("Priority")
    sprint_field_id, sprint_map = get_field_options("Sprint")
    _, status_map = get_field_options("Status")
    todo_id = status_map["Todo"]

    print(f"\n  Creating {len(new_items)} cards...")
    for i, item in enumerate(new_items):
        safe_title = escape_graphql(item["title"])
        safe_body = escape_graphql(item["description"])

        query = f'''
        mutation {{
          addProjectV2DraftIssue(input: {{
            projectId: "{PROJECT_ID}"
            title: "{safe_title}"
            body: "{safe_body}"
          }}) {{
            projectItem {{ id }}
          }}
        }}
        '''
        result = gh_graphql(query)
        if result.get("data") is None:
            print(f"    FAIL [{i+1}/{len(new_items)}]: {item['title']}")
            continue

        item_id = result["data"]["addProjectV2DraftIssue"]["projectItem"]["id"]

        set_field(item_id, STATUS_FIELD_ID, todo_id)

        kind_option_id = kind_map.get(item["kind"])
        if kind_option_id:
            set_field(item_id, kind_field_id, kind_option_id)

        if item["priority"] and item["priority"] in priority_map:
            set_field(item_id, priority_field_id, priority_map[item["priority"]])

        sprint = item.get("sprint")
        if sprint and sprint in sprint_map:
            set_field(item_id, sprint_field_id, sprint_map[sprint])

        sprint_label = sprint or "-"
        print(f"    OK [{i+1}/{len(new_items)}]: {item['title']} -> {sprint_label}")
        time.sleep(0.3)

    return new_items


def sync_sprints_to_board(
    doc_items: list[dict],
    board_items: list[dict],
    apply: bool = False,
) -> int:
    """Doc → board: backfill Sprint field on cards whose doc item has a [SN] tag."""
    # Build lookup: normalized title → sprint from doc
    doc_sprints = {}
    for item in doc_items:
        if item.get("sprint"):
            doc_sprints[normalize(item["title"])] = item["sprint"]

    # Find board items that have no sprint or a different sprint
    to_update = []
    for item in board_items:
        doc_sprint = doc_sprints.get(item["normalized"])
        if doc_sprint and item.get("sprint") != doc_sprint:
            to_update.append((item, doc_sprint))

    if not to_update:
        return 0

    print(f"\n  {len(to_update)} card(s) need Sprint update:")
    for item, sprint in to_update:
        old = item.get("sprint") or "(none)"
        print(f"    {item['title']}: {old} → {sprint}")

    if not apply:
        return len(to_update)

    sprint_field_id, sprint_map = get_field_options("Sprint")
    updated = 0
    for item, sprint in to_update:
        option_id = sprint_map.get(sprint)
        if option_id:
            set_field(item["id"], sprint_field_id, option_id)
            updated += 1
            time.sleep(0.2)
        else:
            print(f"  ! no '{sprint}' option on the board's Sprint field; "
                  f"skipped: {item['title']}")

    print(f"  Updated {updated} card(s)")
    return updated


# ---------------------------------------------------------------------------
# mark-done (explicit)
# ---------------------------------------------------------------------------

def mark_done(terms: list[str], apply: bool = False) -> None:
    """Move specific items to Done on the board and strike through in the doc."""
    print(f"Searching for {len(terms)} item(s)...\n")

    print("Fetching board items...")
    board_items = get_all_board_items()
    print(f"  {len(board_items)} items on board\n")

    # Find matches
    matches = []
    for term in terms:
        norm_term = normalize(term)
        found = [item for item in board_items if norm_term in item["normalized"]]
        if not found:
            print(f"  WARNING: no match for '{term}'")
        elif len(found) > 1:
            print(f"  WARNING: '{term}' matched {len(found)} items:")
            for f in found:
                print(f"    - {f['title']} [{f['status'] or 'no status'}]")
            print(f"    Using first match: {found[0]['title']}")
            matches.append(found[0])
        else:
            matches.append(found[0])

    if not matches:
        print("\nNo matches found. Nothing to do.")
        return

    to_update = [m for m in matches if m["status"] != "Done"]
    already_done = [m for m in matches if m["status"] == "Done"]

    if already_done:
        print(f"\nAlready Done ({len(already_done)}):")
        for m in already_done:
            print(f"  - {m['title']}")

    if to_update:
        print(f"\nWill move to Done ({len(to_update)}):")
        for m in to_update:
            print(f"  - {m['title']} [{m['status'] or 'no status'}]")

    # Strike through in doc
    all_titles = {m["title"] for m in matches}
    normalized_titles = {normalize(t) for t in all_titles}

    def strike_transform(text: str, quiet: bool = False) -> tuple[str, int]:
        changes = 0
        new_lines = []
        for line in wave_io.lines_of(text):
            m = _LINE_RE.match(line)
            if not m:
                new_lines.append(line)
                continue

            sprint_tag = m.group(2) or ""
            had_strike = bool(m.group(4))
            title = m.group(5).replace("~~", "").strip()

            if normalize(title) in normalized_titles and not had_strike:
                prefix = m.group(1)
                rest = m.group(8)
                eol = "\n" if line.endswith("\n") else ""
                new_lines.append(f"{prefix}{sprint_tag}**~~{title}~~**{rest}{eol}")
                changes += 1
                if not quiet:
                    print(f"  STRIKE: {title}")
            else:
                new_lines.append(line)
        return "".join(new_lines), changes

    with open(FILE, encoding="utf-8") as f:
        doc_changes = strike_transform(f.read())[1]

    if not apply:
        if to_update or doc_changes:
            print(f"\nRun with --apply to move {len(to_update)} card(s) to Done "
                  f"and apply {doc_changes} strikethrough(s).")
        return

    # Write doc
    if doc_changes > 0:
        # the safe writer: re-read under a lock, backed up, checked again before the swap
        applied = wave_io.rewrite(Path(FILE), lambda t: strike_transform(t, quiet=True))
        print(f"\n  Applied {applied} strikethrough(s) to {FILE}")

    # Move cards to Done
    if to_update:
        _, status_map = get_field_options("Status")
        done_id = status_map.get("Done")
        if not done_id:
            print("ERROR: no 'Done' option found on Status field", file=sys.stderr)
            sys.exit(1)

        print(f"\n  Moving {len(to_update)} card(s) to Done...")
        for m in to_update:
            set_field(m["id"], STATUS_FIELD_ID, done_id)
            print(f"    OK: {m['title']}")
            time.sleep(0.3)

    total = len(to_update) + len(already_done)
    print(f"\nDone! {total} item(s) marked as Done.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    args = sys.argv[1:]

    # mark-done mode
    if args and args[0] == "mark-done":
        apply = "--apply" in args
        terms = [a for a in args[1:] if a != "--apply"]
        mark_done(terms, apply)
        return

    # Default: bidirectional sync
    apply = "--apply" in args

    print("=" * 60)
    print("Bidirectional sync: 100days.md ↔ GitHub Projects board")
    print("=" * 60)

    print("\nFetching board items...")
    board_items = get_all_board_items()
    print(f"  {len(board_items)} items on board")

    print("\nParsing 100days.md...")
    doc_items = parse_doc()
    print(f"  {len(doc_items)} items in doc")

    # 1. Board → doc: strikethrough
    print("\n--- Board → Doc: strikethrough sync ---")
    done_changes = sync_done_to_doc(board_items, FILE, apply)
    if done_changes == 0:
        print("  No strikethrough changes needed")
    if report_hand_struck_open(board_items, FILE):
        print("  (report only — if finished: scripts/sync_100days.py mark-done \"<title>\")")

    # 2. Doc → board: new cards
    print("\n--- Doc → Board: new cards ---")
    new_items = sync_new_to_board(doc_items, board_items, apply)
    if not new_items:
        print("  No new cards needed — doc and board are in sync")

    # 3. Doc → board: sprint backfill
    print("\n--- Doc → Board: sprint backfill ---")
    sprint_updates = sync_sprints_to_board(doc_items, board_items, apply)
    if sprint_updates == 0:
        print("  No sprint updates needed")

    # Summary
    print("\n" + "=" * 60)
    if not apply:
        total = done_changes + len(new_items) + sprint_updates
        if total > 0:
            print(f"Dry run complete. {total} change(s) pending. Run with --apply.")
        else:
            print("Everything is in sync!")
    else:
        print("Sync complete!")
    print("Board: https://github.com/users/cassiocassio/projects/1")


if __name__ == "__main__":
    try:
        main()
    except wave_io.Refusal as e:                  # the safe writer said no: say so plainly, and exit non-zero for the caller
        print(f"nothing more was written to 100days.md: {e.code}. Run it again.", file=sys.stderr)
        sys.exit(1)
