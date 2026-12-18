#!/usr/bin/env python3
"""Start a new Alembic migration the way the rulebook requires.

    .venv/bin/python scripts/new-migration.py "quote colours"

Writes ``bristlenose/server/alembic/versions/030_quote_colours.py`` (the next ordinal
in the filename, for people) with a random 12-hex-digit revision id (for Alembic), the
current head as its parent, and a header listing what the change must satisfy. Read
``docs/design-schema-evolution.md`` before filling it in; the tests named in the header
enforce it.
"""

from __future__ import annotations

import ast
import re
import secrets
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSIONS = ROOT / "bristlenose" / "server" / "alembic" / "versions"

TEMPLATE = '''"""{title}.

TODO: what this changes for the researcher, and why it needs a migration.

Rulebook (docs/design-schema-evolution.md), checked by tests that fail:
- Additive only (R3): new tables, or new columns that are nullable or have a
  server_default. Renaming, dropping or re-meaning anything is expand-then-contract.
- Plain SQL and Alembic operations only; never import bristlenose (R5,
  tests/test_schema_rules.py). Write out any table shape you need here.
- Guard every step: this runs after create_all() on a brand-new study, so a table or
  column may already exist (see the _has_* helpers below).
- Researcher work is never lost (tests/test_study_upgrade_corpus.py upgrades every
  released study format through this file and compares every value). A deliberate
  conversion needs a CONVERSIONS entry there with a verifier.
- Add the same column/table to models.py with the same server_default, so a new
  study and an upgraded one agree (the corpus test's schema rule).
- Once a release ships this file, it never changes (R2,
  tests/fixtures/released-migrations.json). Fix mistakes with a new migration.
- Every build up to 0.49.0 refuses a study this migration has touched; a newer
  build is needed to open it. Add migrations rarely.

Revision ID: {rev}
Revises: {down}
Create Date: {today}
"""

import sqlalchemy as sa
from alembic import op

revision = "{rev}"
down_revision = "{down}"
branch_labels = None
depends_on = None
{provisional}

def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(c["name"] == column for c in sa.inspect(op.get_bind()).get_columns(table))


def upgrade() -> None:
    raise NotImplementedError("write the migration")


def downgrade() -> None:
    raise NotImplementedError("forward-only: a study is never downgraded")
'''


def _attr(path: Path, name: str) -> object:
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    return None


# Off main, a migration is a branch's draft (docs/design-branch-studies.md): a study it
# upgrades opens in no build but that branch's, so the Mac asks before every such upgrade
# (db.upgrade_needs_consent), and tests/test_no_provisional_migrations.py keeps it off main.
PROVISIONAL_BLOCK = """
# A branch's draft: renumber after main's head and delete this line before merging
# (docs/design-branch-studies.md § Landing a branch's migration).
PROVISIONAL = True
"""


def _branch() -> str:
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--abbrev-ref", "HEAD"],
                             capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return out.stdout.strip() or "unknown"


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        print(__doc__)
        return 2
    title = sys.argv[1].strip()
    files = sorted(p for p in VERSIONS.glob("[0-9][0-9][0-9]_*.py"))
    revs = {_attr(p, "revision"): p for p in files}
    downs = {_attr(p, "down_revision") for p in files}
    heads = [r for r in revs if r not in downs]
    if len(heads) != 1:
        print(f"the chain has {len(heads)} heads ({heads}); merge them first", file=sys.stderr)
        return 1
    ordinal = max(int(p.name[:3]) for p in files) + 1
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:40]
    path = VERSIONS / f"{ordinal:03d}_{slug}.py"
    rev = secrets.token_hex(6)
    branch = _branch()
    provisional = "" if branch == "main" else PROVISIONAL_BLOCK
    path.write_text(TEMPLATE.format(title=title[0].upper() + title[1:], rev=rev,
                                    down=heads[0], today=date.today().isoformat(),
                                    provisional=provisional),
                    encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)} (revision {rev}, after {heads[0]})")
    if provisional:
        print(f"  a draft of branch {branch!r}: before it merges, give it a new id after "
              "main's head and delete PROVISIONAL (docs/design-branch-studies.md)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
