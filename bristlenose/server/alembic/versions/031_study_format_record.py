"""Study format record: which build last changed the study's format (R8, plan step 6).

A one-row table naming the version, build, migration head and channel (store, dmg,
debug, brew, pipx, uv, pip, snap…) of the last build that created or upgraded the study, so a build too old to open it can say who made it newer
("Bristlenose 0.51", "a development build") instead of only "a newer Bristlenose". The
row is written by ``db.run_migrations`` inside the upgrade's own transaction; this file
only makes the table (R5: a migration never imports bristlenose). It also stamps
``PRAGMA application_id`` with Bristlenose's number (R8), in the file's header: no
build reads it yet, and builds up to 0.49.0 ignore it.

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

Revision ID: 4ea9999212a0
Revises: 3ad923b8d287
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "4ea9999212a0"
down_revision = "3ad923b8d287"
branch_labels = None
depends_on = None


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(c["name"] == column for c in sa.inspect(op.get_bind()).get_columns(table))


#: "BRNS" as a big-endian integer; ``study_format.APPLICATION_ID`` must agree.
APPLICATION_ID = 0x42524E53


def upgrade() -> None:
    if not _has_table("study_format"):
        op.create_table(
            "study_format",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("version", sa.String(40), nullable=False, server_default=""),
            sa.Column("build", sa.String(80), nullable=False, server_default=""),
            sa.Column("head", sa.String(40), nullable=False, server_default=""),
            sa.Column("channel", sa.String(20), nullable=False, server_default=""),
            sa.Column("written_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
    op.execute(sa.text(f"PRAGMA application_id = {APPLICATION_ID}"))


def downgrade() -> None:
    raise NotImplementedError("forward-only: a study is never downgraded")
