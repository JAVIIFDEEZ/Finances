"""The strategies that incubate, as they were fixed (ADR-0074, ADR-0075).

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from investinglab_api.persistence import ddl

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

FINITE = "'Infinity'::float8"
"""Upper bound that also leaves out NaN, which PostgreSQL sorts above every number."""


def upgrade() -> None:
    """An append-only table of one owner: what was fixed, and when the store received it."""
    op.create_table(
        "incubations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("frequency", sa.Text(), nullable=False),
        sa.Column("strategy", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("strategy_hash", sa.Text(), nullable=False),
        sa.Column("profile", sa.Text(), nullable=True),
        sa.Column("taxable", sa.Boolean(), nullable=True),
        sa.Column("commission_bps", sa.Double(), nullable=True),
        sa.Column("minimum_commission", sa.Double(), nullable=True),
        sa.Column("slippage_bps", sa.Double(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_incubations"),
        sa.UniqueConstraint(
            "owner_id",
            "symbol",
            "frequency",
            "strategy_hash",
            name="uq_incubations_owner_id_symbol_frequency_strategy_hash",
        ),
        sa.UniqueConstraint("id", "owner_id", name="uq_incubations_id_owner_id"),
        sa.CheckConstraint("owner_id <> ''", name="ck_incubations_owner_not_empty"),
        sa.CheckConstraint("symbol <> ''", name="ck_incubations_symbol_not_empty"),
        sa.CheckConstraint(
            "strategy_hash ~ '^[0-9a-f]{12}$'", name="ck_incubations_strategy_hash_hex"
        ),
        sa.CheckConstraint(
            "profile IS NULL OR profile <> ''", name="ck_incubations_profile_not_empty"
        ),
        sa.CheckConstraint(
            f"commission_bps IS NULL OR (commission_bps >= 0 AND commission_bps < {FINITE})",
            name="ck_incubations_commission_not_negative",
        ),
        sa.CheckConstraint(
            "minimum_commission IS NULL OR "
            f"(minimum_commission >= 0 AND minimum_commission < {FINITE})",
            name="ck_incubations_minimum_commission_not_negative",
        ),
        sa.CheckConstraint(
            f"slippage_bps IS NULL OR (slippage_bps >= 0 AND slippage_bps < {FINITE})",
            name="ck_incubations_slippage_not_negative",
        ),
        sa.CheckConstraint(
            f"initial_capital > 0 AND initial_capital < {FINITE}",
            name="ck_incubations_capital_positive",
        ),
        sa.CheckConstraint(
            f"min_days >= 14 AND min_days < {FINITE}", name="ck_incubations_min_days_floor"
        ),
        sa.CheckConstraint("min_trades >= 5", name="ck_incubations_min_trades_floor"),
        sa.CheckConstraint("min_psr >= 0.95 AND min_psr < 1", name="ck_incubations_min_psr_floor"),
        sa.CheckConstraint(
            f"benchmark_sharpe >= 0 AND benchmark_sharpe < {FINITE}",
            name="ck_incubations_benchmark_sharpe_floor",
        ),
        sa.CheckConstraint(
            "decay_min_trades BETWEEN 0 AND 5", name="ck_incubations_decay_min_trades_ceiling"
        ),
        sa.CheckConstraint(
            "max_drawdown > 0 AND max_drawdown <= 0.20",
            name="ck_incubations_max_drawdown_ceiling",
        ),
        sa.CheckConstraint(
            "max_loss > 0 AND max_loss <= 0.10", name="ck_incubations_max_loss_ceiling"
        ),
    )
    op.create_index("ix_incubations_owner_fixed", "incubations", ["owner_id", "fixed_at", "id"])
    for statement in (*ddl.owner_isolation("incubations"), *ddl.append_only("incubations")):
        op.execute(statement)
    op.execute(ddl.grant_to_app("incubations", "SELECT, INSERT"))


def downgrade() -> None:
    """Drop the incubations: the evidence of when each strategy was fixed goes with them."""
    op.drop_table("incubations")
