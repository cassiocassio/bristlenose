"""The notebook: ``notebooks``, ``notebook_blocks``, and ``projects.analysis_gen``.

One editable page per project (docs/design-notebook.md §4). The document lives in
``notebooks.doc``; each piece of evidence in it is a row of ``notebook_blocks``,
which the document names by block id only. ``projects.analysis_gen`` names the
analysis a database holds, so a reference minted against another one is refused.

Guarded per the Alembic discipline: ``upgrade()`` runs on a fresh DB too, after
``create_all()``, so the tables may already be there; the column is added only
where ``create_all`` could not add it (an existing ``projects`` table), and the
backfill gives every existing project an id of its own.

Revision ID: 030
Revises: 029
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "030"
down_revision = "029"
branch_labels = None
depends_on = None


def _inspector() -> sa.engine.reflection.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(table: str) -> bool:
    return table in _inspector().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(c["name"] == column for c in _inspector().get_columns(table))


def upgrade() -> None:
    if not _has_column("projects", "analysis_gen"):
        with op.batch_alter_table("projects") as batch:
            batch.add_column(sa.Column("analysis_gen", sa.String(32), nullable=True))
    # Every project gets an analysis id now, so no stored reference ever compares
    # against a missing one (which would read as "another analysis").
    op.execute(
        sa.text(
            "UPDATE projects SET analysis_gen = lower(hex(randomblob(16))) "
            "WHERE analysis_gen IS NULL"
        )
    )
    if not _has_table("notebooks"):
        op.create_table(
            "notebooks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "project_id", sa.Integer(), sa.ForeignKey("projects.id"),
                nullable=False, unique=True,
            ),
            sa.Column("doc", sa.Text(), nullable=False, server_default=""),
            sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("lineage", sa.String(32), nullable=False),
            sa.Column("lease_holder", sa.String(64), nullable=True),
            sa.Column("lease_expires", sa.DateTime(), nullable=True),
            sa.Column("removed_notice", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
    if not _has_table("notebook_blocks"):
        op.create_table(
            "notebook_blocks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "notebook_id", sa.Integer(), sa.ForeignKey("notebooks.id"), nullable=False
            ),
            sa.Column(
                "project_id", sa.Integer(), sa.ForeignKey("projects.id"), nullable=False
            ),
            sa.Column("block_id", sa.String(36), nullable=False),
            sa.Column("kind", sa.String(20), nullable=False),
            sa.Column("ref", sa.Text(), nullable=False),
            sa.Column(
                "quote_id", sa.Integer(),
                sa.ForeignKey("quotes.id", ondelete="SET NULL"), nullable=True,
            ),
            sa.Column("analysis_gen", sa.String(32), nullable=True),
            sa.Column("title", sa.Text(), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("clip_open", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("attached", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("detached_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("notebook_id", "block_id", name="uq_notebook_block_id"),
        )
        op.create_index("ix_notebook_blocks_notebook_id", "notebook_blocks", ["notebook_id"])
        op.create_index("ix_notebook_blocks_project_id", "notebook_blocks", ["project_id"])
        op.create_index("ix_notebook_blocks_quote_id", "notebook_blocks", ["quote_id"])
        op.create_index(
            "uq_notebook_attached_quote",
            "notebook_blocks",
            ["notebook_id", "quote_id"],
            unique=True,
            sqlite_where=sa.text("attached = 1 AND quote_id IS NOT NULL"),
        )


def downgrade() -> None:
    raise NotImplementedError("Downgrade is not supported")
