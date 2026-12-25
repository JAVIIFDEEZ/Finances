"""The portfolios that incubate, as they were fixed (ADR-0090).

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from investinglab_api.persistence import ddl

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

FINITE = "'Infinity'::float8"
"""Upper bound that also leaves out NaN, which PostgreSQL sorts above every number."""


def upgrade() -> None:
    """An append-only table of one owner: what was fixed, and when the store received it."""
    op.create_table(
        "portfolio_incubations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("definition_hash", sa.Text(), nullable=False),
        sa.Column("members", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("initial_capital", sa.Double(), nullable=False),
        sa.Column("min_days", sa.Double(), nullable=False),
        sa.Column("min_trades", sa.Integer(), nullable=False),
        sa.Column("require_profitable", sa.Boolean(), nullable=False),
        sa.Column("min_psr", sa.Double(), nullable=False),
        sa.Column("benchmark_sharpe", sa.Double(), nullable=False),
        sa.Column("decay_min_trades", sa.Integer(), nullable=False),
        sa.Column("max_drawdown", sa.Double(), nullable=False),
        sa.Column("max_loss", sa.Double(), nullable=False),
        sa.Column("fixed_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_portfolio_incubations"),
        sa.UniqueConstraint(
            "owner_id",
            "definition_hash",
            name="uq_portfolio_incubations_owner_id_definition_hash",
        ),
        sa.UniqueConstraint("id", "owner_id", name="uq_portfolio_incubations_id_owner_id"),
        sa.CheckConstraint("owner_id <> ''", name="ck_portfolio_incubations_owner_not_empty"),
        sa.CheckConstraint(
            "definition_hash ~ '^[0-9a-f]{12}$'",
            name="ck_portfolio_incubations_definition_hash_hex",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(members) = 'array' AND jsonb_array_length(members) BETWEEN 2 AND 8",
            name="ck_portfolio_incubations_members_two_to_eight",
        ),
        sa.CheckConstraint(
            f"initial_capital > 0 AND initial_capital < {FINITE}",
            name="ck_portfolio_incubations_capital_positive",
        ),
        sa.CheckConstraint(
            f"min_days >= 14 AND min_days < {FINITE}",
            name="ck_portfolio_incubations_min_days_floor",
        ),
        sa.CheckConstraint("min_trades >= 5", name="ck_portfolio_incubations_min_trades_floor"),
        sa.CheckConstraint(
            "min_psr >= 0.95 AND min_psr < 1", name="ck_portfolio_incubations_min_psr_floor"
        ),
        sa.CheckConstraint(
            f"benchmark_sharpe >= 0 AND benchmark_sharpe < {FINITE}",
            name="ck_portfolio_incubations_benchmark_sharpe_floor",
        ),
        sa.CheckConstraint(
            "decay_min_trades BETWEEN 0 AND 5",
            name="ck_portfolio_incubations_decay_min_trades_ceiling",
        ),
        sa.CheckConstraint(
            "max_drawdown > 0 AND max_drawdown <= 0.20",
            name="ck_portfolio_incubations_max_drawdown_ceiling",
        ),
        sa.CheckConstraint(
            "max_loss > 0 AND max_loss <= 0.10",
            name="ck_portfolio_incubations_max_loss_ceiling",
        ),
    )
    op.create_index(
        "ix_portfolio_incubations_owner_fixed",
        "portfolio_incubations",
        ["owner_id", "fixed_at", "id"],
    )
    table = "portfolio_incubations"
    for statement in (*ddl.owner_isolation(table), *ddl.append_only(table)):
        op.execute(statement)
    op.execute(ddl.grant_to_app(table, "SELECT, INSERT"))


def downgrade() -> None:
    """Drop the portfolios: the evidence of when each one was fixed goes with them."""
    op.drop_table("portfolio_incubations")
