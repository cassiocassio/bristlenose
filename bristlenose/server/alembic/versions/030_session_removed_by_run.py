"""Session removed by run: when a run's ingest left this session out.

Opening a study used to delete every session whose transcript it could not find, with
its quotes, stars, tags and edits: a moved, unsynced or half-copied folder cost the
researcher their work (docs/design-schema-evolution.md, plan step 3). A session now
goes only when a completed run recorded that it left it out, which is what removing a
recording (or withdrawing consent) and running again does. Nullable, no default: every
session in an existing study starts as "not removed", which is what it was.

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

Revision ID: 3ad923b8d287
Revises: 029
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "3ad923b8d287"
down_revision = "029"
branch_labels = None
depends_on = None


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(c["name"] == column for c in sa.inspect(op.get_bind()).get_columns(table))


def upgrade() -> None:
    if _has_table("sessions") and not _has_column("sessions", "removed_by_run_at"):
        op.add_column("sessions", sa.Column("removed_by_run_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    raise NotImplementedError("forward-only: a study is never downgraded")
