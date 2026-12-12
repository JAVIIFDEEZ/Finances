"""The calls of the direction model and their outcomes (ADR-0070, ADR-0071).

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from investinglab_api.persistence import ddl

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

FINITE = "'Infinity'::float8"
"""Upper bound that also leaves out NaN, which PostgreSQL sorts above every number."""


def upgrade() -> None:
    """Two append-only tables of one owner each: what was called, and how it turned out."""
    op.create_table(
        "prediction_calls",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("frequency", sa.Text(), nullable=False),
        sa.Column("horizon", sa.Integer(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("bar", postgresql.TIMESTAMP(timezone=False), nullable=False),
        sa.Column("close", sa.Double(), nullable=False),
        sa.Column("call", sa.Text(), nullable=False),
        sa.Column("probability", sa.Double(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("promised", sa.Double(), nullable=False),
        sa.Column("made_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("continuous", sa.Boolean(), nullable=False),
        sa.Column("set_up", sa.Boolean(), nullable=True),
        sa.Column("set_down", sa.Boolean(), nullable=True),
        sa.Column("alpha", sa.Double(), nullable=True),
        sa.Column("recorded_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_prediction_calls"),
        sa.UniqueConstraint(
            "owner_id",
            "symbol",
            "frequency",
            "horizon",
            "model",
            "bar",
            name="uq_prediction_calls_owner_id_symbol_frequency_horizon_model_bar",
        ),
        sa.UniqueConstraint("id", "owner_id", name="uq_prediction_calls_id_owner_id"),
        sa.CheckConstraint("owner_id <> ''", name="ck_prediction_calls_owner_not_empty"),
        sa.CheckConstraint("symbol <> ''", name="ck_prediction_calls_symbol_not_empty"),
        sa.CheckConstraint("model <> ''", name="ck_prediction_calls_model_not_empty"),
        sa.CheckConstraint("horizon >= 1", name="ck_prediction_calls_horizon_positive"),
        sa.CheckConstraint(
            f"close > 0 AND close < {FINITE}", name="ck_prediction_calls_close_positive"
        ),
        sa.CheckConstraint(
            "probability BETWEEN 0 AND 1", name="ck_prediction_calls_probability_fraction"
        ),
        sa.CheckConstraint(
            "promised BETWEEN 0 AND 1", name="ck_prediction_calls_promised_fraction"
        ),
        sa.CheckConstraint(
            "call IN ('up', 'down', 'both', 'neither', 'neutral')",
            name="ck_prediction_calls_call_known",
        ),
        sa.CheckConstraint(
            "verdict IN ('edge', 'weak', 'no_edge')", name="ck_prediction_calls_verdict_known"
        ),
        sa.CheckConstraint(
            "(alpha IS NULL) = (set_up IS NULL) AND (alpha IS NULL) = (set_down IS NULL)",
            name="ck_prediction_calls_set_with_alpha",
        ),
        sa.CheckConstraint(
            "alpha IS NULL OR (alpha > 0 AND alpha < 1)",
            name="ck_prediction_calls_alpha_fraction",
        ),
    )
    op.create_index(
        "ix_prediction_calls_owner_made",
        "prediction_calls",
        ["owner_id", "made_at", "recorded_at"],
    )
    op.create_table(
        "prediction_outcomes",
        sa.Column("call_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("target", postgresql.TIMESTAMP(timezone=False), nullable=True),
        sa.Column("start_close", sa.Double(), nullable=True),
        sa.Column("end_close", sa.Double(), nullable=True),
        sa.Column("revised", sa.Boolean(), nullable=False),
        sa.Column("settled_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("call_id", name="pk_prediction_outcomes"),
        sa.ForeignKeyConstraint(
            ["call_id", "owner_id"],
            ["prediction_calls.id", "prediction_calls.owner_id"],
            name="fk_prediction_outcomes_call_id_prediction_calls",
        ),
        sa.CheckConstraint(
            "status IN ('resolved', 'gap', 'lost')", name="ck_prediction_outcomes_status_final"
        ),
        sa.CheckConstraint(
            "(status = 'resolved') = (start_close IS NOT NULL AND end_close IS NOT NULL)",
            name="ck_prediction_outcomes_closes_when_resolved",
        ),
        sa.CheckConstraint(
            "status <> 'lost' OR target IS NULL",
            name="ck_prediction_outcomes_no_target_when_lost",
        ),
        sa.CheckConstraint(
            "status = 'resolved' OR NOT revised",
            name="ck_prediction_outcomes_revised_when_resolved",
        ),
        sa.CheckConstraint(
            f"start_close IS NULL OR (start_close > 0 AND start_close < {FINITE})",
            name="ck_prediction_outcomes_start_positive",
        ),
        sa.CheckConstraint(
            f"end_close IS NULL OR (end_close > 0 AND end_close < {FINITE})",
            name="ck_prediction_outcomes_end_positive",
        ),
    )
    for table in ("prediction_calls", "prediction_outcomes"):
        for statement in (*ddl.owner_isolation(table), *ddl.append_only(table)):
            op.execute(statement)
        op.execute(ddl.grant_to_app(table, "SELECT, INSERT"))


def downgrade() -> None:
    """Drop the calls and their outcomes: the evidence of the live record goes with them."""
    op.drop_table("prediction_outcomes")
    op.drop_table("prediction_calls")
