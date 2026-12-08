"""A signal block's own version of its card: ``notebook_blocks.card``.

The researcher's words in place of a generated card's (``text``, by piece id)
and the pieces they removed from it (``hidden``), in this notebook only: nothing is written
back to the Signals lens (owner, 8 Dec 2026;
docs/design-notebook-editing-generated.md §0). JSON text, NULL for "as
generated". Like ``title``, ``note`` and ``clip_open``, it belongs to the block.

Guarded per the Alembic discipline: ``upgrade()`` runs on a fresh DB too, after
``create_all()``, where the column is already there.

Revision ID: 031
Revises: 030
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from alembic import op

revision = "031"
down_revision = "030"
branch_labels = None
depends_on = None


def _has_column(table: str, column: str) -> bool:
    return any(c["name"] == column for c in sa.inspect(op.get_bind()).get_columns(table))


def upgrade() -> None:
    if not _has_column("notebook_blocks", "card"):
        with op.batch_alter_table("notebook_blocks") as batch:
            batch.add_column(sa.Column("card", sa.Text(), nullable=True))


def downgrade() -> None:
    raise NotImplementedError("Downgrade is not supported")
