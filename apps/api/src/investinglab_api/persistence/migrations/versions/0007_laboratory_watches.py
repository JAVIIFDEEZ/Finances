"""The markets the Laboratory searches every night (ADR-0077).

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from investinglab_api.persistence import ddl

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """A table of one owner's watches: configuration, so it is changed and removed."""
    op.create_table(
        "laboratory_watches",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("frequency", sa.Text(), nullable=False),
        sa.Column("parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("next_night", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("last_night", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("last_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("nights", sa.Integer(), nullable=False),
        sa.Column("skipped", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_laboratory_watches"),
        sa.UniqueConstraint(
            "owner_id",
            "symbol",
            "frequency",
            name="uq_laboratory_watches_owner_id_symbol_frequency",
        ),
        sa.CheckConstraint("owner_id <> ''", name="ck_laboratory_watches_owner_not_empty"),
        sa.CheckConstraint("symbol <> ''", name="ck_laboratory_watches_symbol_not_empty"),
        sa.CheckConstraint(
            "jsonb_typeof(parameters) = 'object' AND NOT parameters ?| "
            "ARRAY['end', 'frequency', 'seed', 'start', 'symbol']",
            name="ck_laboratory_watches_parameters_leave_out_market_seed_and_dates",
        ),
        sa.CheckConstraint(
            "nights >= 0 AND skipped >= 0", name="ck_laboratory_watches_counts_not_negative"
        ),
        sa.CheckConstraint(
            "(last_night IS NULL) = (last_job_id IS NULL) AND (last_night IS NULL) = (nights = 0)",
            name="ck_laboratory_watches_last_night_with_its_job",
        ),
    )
    table = "laboratory_watches"
    for statement in ddl.owner_isolation(table):
        op.execute(statement)
    op.execute(ddl.grant_to_app(table, "SELECT, INSERT, UPDATE, DELETE"))


def downgrade() -> None:
    """Drop the watches: their nights find nothing and end. Their searches stay recorded."""
    op.drop_table("laboratory_watches")
