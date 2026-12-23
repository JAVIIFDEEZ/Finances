"""The strategies each Laboratory search found, as they were judged (ADR-0087).

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from investinglab_api.persistence import ddl

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

FINITE = "'Infinity'::float8"
"""Upper bound that also leaves out NaN, which PostgreSQL sorts above every number."""


def upgrade() -> None:
    """An append-only table of one owner: each search's finalists, with verdict and holdout."""
    op.create_unique_constraint(
        "uq_laboratory_searches_id_owner_id", "laboratory_searches", ["id", "owner_id"]
    )
    op.create_table(
        "laboratory_strategies",
        sa.Column("search_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("definition_hash", sa.Text(), nullable=False),
        sa.Column("definition", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("standing", sa.Text(), nullable=False),
        sa.Column("fitness", sa.Double(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("holdout_sharpe", sa.Double(), nullable=True),
        sa.Column("holdout_return", sa.Double(), nullable=False),
        sa.Column("holdout_trades", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("search_id", "rank", name="pk_laboratory_strategies"),
        sa.UniqueConstraint(
            "search_id",
            "definition_hash",
            name="uq_laboratory_strategies_search_id_definition_hash",
        ),
        sa.ForeignKeyConstraint(
            ["search_id", "owner_id"],
            ["laboratory_searches.id", "laboratory_searches.owner_id"],
            name="fk_laboratory_strategies_search_id_laboratory_searches",
        ),
        sa.CheckConstraint("rank >= 0", name="ck_laboratory_strategies_rank_not_negative"),
        sa.CheckConstraint(
            "definition_hash ~ '^[0-9a-f]{12}$'",
            name="ck_laboratory_strategies_definition_hash_format",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(definition) = 'object'",
            name="ck_laboratory_strategies_definition_object",
        ),
        sa.CheckConstraint(
            "standing IN ('validated', 'candidate')",
            name="ck_laboratory_strategies_standing_finalist",
        ),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name="ck_laboratory_strategies_score_scale"),
        sa.CheckConstraint(
            f"fitness > -{FINITE} AND fitness < {FINITE}",
            name="ck_laboratory_strategies_fitness_finite",
        ),
        sa.CheckConstraint(
            f"holdout_sharpe IS NULL OR (holdout_sharpe > -{FINITE} AND holdout_sharpe < {FINITE})",
            name="ck_laboratory_strategies_holdout_sharpe_finite",
        ),
        sa.CheckConstraint(
            f"holdout_return >= -1 AND holdout_return < {FINITE}",
            name="ck_laboratory_strategies_holdout_return_finite",
        ),
        sa.CheckConstraint(
            "holdout_trades >= 0", name="ck_laboratory_strategies_holdout_trades_not_negative"
        ),
        sa.CheckConstraint(
            "holdout_trades > 0 OR holdout_sharpe IS NULL",
            name="ck_laboratory_strategies_sharpe_needs_trades",
        ),
        sa.CheckConstraint(
            "(standing = 'validated') = COALESCE(holdout_sharpe > 0, false)",
            name="ck_laboratory_strategies_validated_when_it_earned",
        ),
    )
    table = "laboratory_strategies"
    for statement in (*ddl.owner_isolation(table), *ddl.append_only(table)):
        op.execute(statement)
    op.execute(ddl.grant_to_app(table, "SELECT, INSERT"))


def downgrade() -> None:
    """Drop the strategies: the searches keep only their finalists' hashes, as before."""
    op.drop_table("laboratory_strategies")
    op.drop_constraint("uq_laboratory_searches_id_owner_id", "laboratory_searches")
