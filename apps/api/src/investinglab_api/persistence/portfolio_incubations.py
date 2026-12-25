"""The portfolios that incubate, on PostgreSQL (ADR-0090).

One table that only takes ``INSERT``: ``portfolio_incubations``. Triggers refuse any change,
for every role, and row-level security keeps each owner's rows to them. Fixing a portfolio is
one ``INSERT … ON CONFLICT DO NOTHING`` on its owner and definition hash (its members and
weights): the same portfolio again finds the first row, with the moment it was first fixed.

Each member is kept as a JSON object with its strategy's definition and read back with
:func:`~investinglab.domain.strategy.strategy_from_dict`; the core validates the plan again
on every read.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from investinglab.domain.incubation import DecayRule, IncubationPolicy
from investinglab.domain.portfolio_incubation import PortfolioIncubationPlan, PortfolioMember
from investinglab.domain.strategy import strategy_from_dict
from investinglab.domain.time import Frequency
from investinglab.ports import RecordNotFoundError, StoredPortfolioIncubation
from investinglab_api.persistence.models import PortfolioIncubationRow

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from investinglab_api.persistence.database import Database

__all__ = ["SqlPortfolioIncubationStore"]

_KEY = (PortfolioIncubationRow.owner_id, PortfolioIncubationRow.definition_hash)


def _now() -> datetime:
    return datetime.now(UTC)


class SqlPortfolioIncubationStore:
    """:class:`investinglab.ports.PortfolioIncubationStore` on an append-only table.

    Args:
        database: Where the table is.
        clock: When a portfolio is fixed.
    """

    def __init__(self, database: Database, clock: Callable[[], datetime] = _now) -> None:
        self._database = database
        self._clock = clock

    async def fix(
        self, owner: str, plan: PortfolioIncubationPlan
    ) -> tuple[StoredPortfolioIncubation, bool]:
        """Fix a portfolio now; the same members and weights again return the first."""
        statement = (
            insert(PortfolioIncubationRow)
            .values(id=uuid4(), owner_id=owner, fixed_at=self._clock(), **_values(plan))
            .on_conflict_do_nothing(index_elements=list(_KEY))
            .returning(PortfolioIncubationRow)
        )
        async with self._database.transaction(owner) as session:
            created = await session.scalar(statement)
            if created is not None:
                return _stored(created), True
            first = await session.scalar(
                select(PortfolioIncubationRow).where(
                    PortfolioIncubationRow.owner_id == owner,
                    PortfolioIncubationRow.definition_hash == plan.definition_hash,
                )
            )
            if first is None:  # pragma: no cover - the conflict means it is there
                raise RecordNotFoundError("The portfolio incubation that conflicted is gone")
            return _stored(first), False

    async def get(self, owner: str, portfolio_id: UUID) -> StoredPortfolioIncubation:
        """One portfolio of the owner."""
        async with self._database.transaction(owner) as session:
            row = await session.scalar(
                select(PortfolioIncubationRow).where(
                    PortfolioIncubationRow.owner_id == owner,
                    PortfolioIncubationRow.id == portfolio_id,
                )
            )
        if row is None:
            raise RecordNotFoundError(f"No portfolio incubation {portfolio_id}")
        return _stored(row)

    async def list(self, owner: str) -> tuple[StoredPortfolioIncubation, ...]:
        """Every portfolio of the owner, from the most recently fixed."""
        async with self._database.transaction(owner) as session:
            rows = await session.scalars(
                select(PortfolioIncubationRow)
                .where(PortfolioIncubationRow.owner_id == owner)
                .order_by(PortfolioIncubationRow.fixed_at.desc(), PortfolioIncubationRow.id.desc())
            )
            return tuple(_stored(row) for row in rows)


def _member(member: PortfolioMember) -> dict[str, Any]:
    return {
        "symbol": member.symbol,
        "frequency": member.frequency.value,
        "strategy": member.strategy.to_dict(),
        "strategy_hash": member.strategy.definition_hash,
        "weight": member.weight,
        "profile": member.profile,
        "taxable": member.taxable,
        "commission_bps": member.commission_bps,
        "minimum_commission": member.minimum_commission,
        "slippage_bps": member.slippage_bps,
    }


def _values(plan: PortfolioIncubationPlan) -> dict[str, Any]:
    policy = plan.policy
    return {
        "definition_hash": plan.definition_hash,
        "members": [_member(member) for member in plan.members],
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


def _read_member(data: dict[str, Any]) -> PortfolioMember:
    return PortfolioMember(
        symbol=data["symbol"],
        strategy=strategy_from_dict(data["strategy"]),
        weight=float(data["weight"]),
        frequency=Frequency(data["frequency"]),
        profile=data["profile"],
        taxable=data["taxable"],
        commission_bps=data["commission_bps"],
        minimum_commission=data["minimum_commission"],
        slippage_bps=data["slippage_bps"],
    )


def _stored(row: PortfolioIncubationRow) -> StoredPortfolioIncubation:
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
    plan = PortfolioIncubationPlan(
        members=tuple(_read_member(member) for member in row.members),
        initial_capital=row.initial_capital,
        policy=policy,
    )
    return StoredPortfolioIncubation(id=row.id, plan=plan, fixed_at=row.fixed_at)
