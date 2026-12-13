"""The Laboratory's searches, so that each one counts the trials of those before (ADR-0076).

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from investinglab_api.persistence import ddl

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """An append-only table of one owner: each search that ended, and how much it tried."""
    op.create_table(
        "laboratory_searches",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("frequency", sa.Text(), nullable=False),
        sa.Column("first_bar", postgresql.TIMESTAMP(timezone=False), nullable=False),
        sa.Column("holdout_bar", postgresql.TIMESTAMP(timezone=False), nullable=False),
        sa.Column("last_bar", postgresql.TIMESTAMP(timezone=False), nullable=False),
        sa.Column("preset", sa.Text(), nullable=False),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("tried", sa.Integer(), nullable=False),
        sa.Column("prior_tried", sa.BigInteger(), nullable=False),
        sa.Column("refused", sa.Integer(), nullable=False),
        sa.Column("gated", sa.Integer(), nullable=False),
        sa.Column("finalists", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("recorded_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_laboratory_searches"),
        sa.CheckConstraint("owner_id <> ''", name="ck_laboratory_searches_owner_not_empty"),
        sa.CheckConstraint("symbol <> ''", name="ck_laboratory_searches_symbol_not_empty"),
        sa.CheckConstraint("preset <> ''", name="ck_laboratory_searches_preset_not_empty"),
        sa.CheckConstraint(
            "direction IN ('long', 'short', 'both', 'auto')",
            name="ck_laboratory_searches_direction_known",
        ),
        sa.CheckConstraint(
            "seed >= 0 AND tried >= 0 AND prior_tried >= 0 AND refused >= 0 AND gated >= 0",
            name="ck_laboratory_searches_counts_not_negative",
        ),
        sa.CheckConstraint(
            "first_bar <= holdout_bar AND holdout_bar <= last_bar",
            name="ck_laboratory_searches_bars_in_order",
        ),
        sa.CheckConstraint(
            "cardinality(finalists) <= gated AND array_position(finalists, NULL) IS NULL "
            "AND array_to_string(finalists, ' ') ~ '^([0-9a-f]{12}( [0-9a-f]{12})*)?$'",
            name="ck_laboratory_searches_finalists_gated_hashes",
        ),
    )
    op.create_index(
        "ix_laboratory_searches_owner_family",
        "laboratory_searches",
        ["owner_id", "symbol", "frequency"],
    )
    op.create_index(
        "ix_laboratory_searches_owner_recorded",
        "laboratory_searches",
        ["owner_id", "recorded_at", "id"],
    )
    table = "laboratory_searches"
    for statement in (*ddl.owner_isolation(table), *ddl.append_only(table)):
        op.execute(statement)
    op.execute(ddl.grant_to_app(table, "SELECT, INSERT"))


def downgrade() -> None:
    """Drop the searches: the trials they made stop counting for the next ones."""
    op.drop_table("laboratory_searches")
