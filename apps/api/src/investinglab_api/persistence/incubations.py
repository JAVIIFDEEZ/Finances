"""The strategies that incubate, on PostgreSQL (ADR-0075).

One table that only takes ``INSERT``: ``incubations``. Triggers refuse any change, for
every role, and row-level security keeps each owner's rows to them. Fixing a strategy is one
``INSERT … ON CONFLICT DO NOTHING`` on its owner, symbol, frequency and definition hash: the
same strategy again finds the first row, with the moment it was first fixed.

The strategy is kept as its JSON definition and read back with
:func:`~investinglab.domain.strategy.strategy_from_dict`; its hash is stored beside it so that
the key does not depend on how PostgreSQL orders the keys of a JSON object.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from investinglab.domain.incubation import DecayRule, IncubationPlan, IncubationPolicy
from investinglab.domain.strategy import strategy_from_dict
from investinglab.domain.time import Frequency
from investinglab.ports import RecordNotFoundError, StoredIncubation
from investinglab_api.persistence.models import IncubationRow

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from investinglab_api.persistence.database import Database

__all__ = ["SqlIncubationStore"]

_KEY = (
    IncubationRow.owner_id,
    IncubationRow.symbol,
    IncubationRow.frequency,
    IncubationRow.strategy_hash,
)


def _now() -> datetime:
    return datetime.now(UTC)


class SqlIncubationStore:
    """:class:`investinglab.ports.IncubationStore` on an append-only table.

    Args:
        database: Where the table is.
        clock: When a strategy is fixed.
    """

    def __init__(self, database: Database, clock: Callable[[], datetime] = _now) -> None:
        self._database = database
        self._clock = clock

    async def fix(self, owner: str, plan: IncubationPlan) -> tuple[StoredIncubation, bool]:
        """Fix a strategy now; the same one on the same market again returns the first."""
        values = _values(plan)
        statement = (
            insert(IncubationRow)
            .values(id=uuid4(), owner_id=owner, fixed_at=self._clock(), **values)
            .on_conflict_do_nothing(index_elements=list(_KEY))
            .returning(IncubationRow)
        )
        async with self._database.transaction(owner) as session:
            created = await session.scalar(statement)
            if created is not None:
                return _stored(created), True
            first = await session.scalar(
                select(IncubationRow).where(
                    IncubationRow.owner_id == owner,
                    IncubationRow.symbol == values["symbol"],
                    IncubationRow.frequency == values["frequency"],
                    IncubationRow.strategy_hash == values["strategy_hash"],
                )
            )
            if first is None:  # pragma: no cover - the conflict means it is there
                raise RecordNotFoundError("The incubation that conflicted is gone")
            return _stored(first), False

    async def get(self, owner: str, incubation_id: UUID) -> StoredIncubation:
        """One incubation of the owner."""
        async with self._database.transaction(owner) as session:
            row = await session.scalar(
                select(IncubationRow).where(
                    IncubationRow.owner_id == owner, IncubationRow.id == incubation_id
                )
            )
        if row is None:
            raise RecordNotFoundError(f"No incubation {incubation_id}")
        return _stored(row)

    async def list(self, owner: str) -> tuple[StoredIncubation, ...]:
        """Every incubation of the owner, from the most recently fixed."""
        async with self._database.transaction(owner) as session:
            rows = await session.scalars(
                select(IncubationRow)
                .where(IncubationRow.owner_id == owner)
                .order_by(IncubationRow.fixed_at.desc(), IncubationRow.id.desc())
            )
            return tuple(_stored(row) for row in rows)


def _values(plan: IncubationPlan) -> dict[str, Any]:
    policy = plan.policy
    return {
        "symbol": plan.symbol,
        "frequency": plan.frequency.value,
        "strategy": plan.strategy.to_dict(),
        "strategy_hash": plan.strategy.definition_hash,
        "profile": plan.profile,
        "taxable": plan.taxable,
        "commission_bps": plan.commission_bps,
        "minimum_commission": plan.minimum_commission,
        "slippage_bps": plan.slippage_bps,
        "initial_capital": plan.initial_capital,
        "min_days": policy.min_days,
        "min_trades": policy.min_trades,
        "require_profitable": policy.require_profitable,
        "min_psr": policy.min_psr,
        "benchmark_sharpe": policy.benchmark_sharpe,
        "decay_min_trades": policy.decay.min_trades,
        "max_drawdown": policy.decay.max_drawdown,
        "max_loss": policy.decay.max_loss,
    }


def _stored(row: IncubationRow) -> StoredIncubation:
    policy = IncubationPolicy(
        min_days=row.min_days,
        min_trades=row.min_trades,
        require_profitable=row.require_profitable,
        min_psr=row.min_psr,
        benchmark_sharpe=row.benchmark_sharpe,
        decay=DecayRule(
            min_trades=row.decay_min_trades,
            max_drawdown=row.max_drawdown,
            max_loss=row.max_loss,
        ),
    )
    plan = IncubationPlan(
        symbol=row.symbol,
        strategy=strategy_from_dict(row.strategy),
        frequency=Frequency(row.frequency),
        profile=row.profile,
        taxable=row.taxable,
        commission_bps=row.commission_bps,
        minimum_commission=row.minimum_commission,
        slippage_bps=row.slippage_bps,
        initial_capital=row.initial_capital,
        policy=policy,
    )
    return StoredIncubation(id=row.id, plan=plan, fixed_at=row.fixed_at)
