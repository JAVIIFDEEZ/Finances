"""The Laboratory's searches on PostgreSQL (ADR-0076, ADR-0087).

Two tables that only take ``INSERT``: ``laboratory_searches`` and, for each search's
finalists, ``laboratory_strategies``, written in the same transaction. Triggers refuse any
change, for every role, and row-level security keeps each owner's rows to them. A search's
trials are the sum of its family's rows, read in the same database the next search is
recorded in.

Its bars are stored as their labels in UTC without a time zone and read back as the domain
labels them (ADR-0007).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import func, insert, select

from investinglab.analytics.search import SearchDirection, StrategySpec
from investinglab.domain.laboratory import KeptStrategy, SearchRecord, Standing, family_symbol
from investinglab.domain.time import Frequency
from investinglab.ports import (
    SEARCHES_LISTED,
    STRATEGIES_LISTED,
    RecordNotFoundError,
    SearchFamily,
    StoredSearch,
    StoredStrategy,
)
from investinglab_api.persistence.labels import bar_label, stored_bar
from investinglab_api.persistence.models import LaboratorySearchRow, LaboratoryStrategyRow

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from investinglab_api.persistence.database import Database

__all__ = ["SqlSearchRegistry"]


def _now() -> datetime:
    return datetime.now(UTC)


class SqlSearchRegistry:
    """:class:`investinglab.ports.SearchRegistry` on an append-only table.

    Args:
        database: Where the table is.
        clock: When a search is recorded.
    """

    def __init__(self, database: Database, clock: Callable[[], datetime] = _now) -> None:
        self._database = database
        self._clock = clock

    async def record(self, owner: str, search: SearchRecord) -> StoredSearch:
        """Keep a search that has ended, with its finalists, in one transaction."""
        search_id = uuid4()
        statement = (
            insert(LaboratorySearchRow)
            .values(id=search_id, owner_id=owner, recorded_at=self._clock(), **_values(search))
            .returning(LaboratorySearchRow)
        )
        async with self._database.transaction(owner) as session:
            row = await session.scalar(statement)
            if row is None:  # pragma: no cover - an INSERT … RETURNING returns its row
                raise RuntimeError("The search was not recorded")
            if search.strategies:
                await session.execute(
                    insert(LaboratoryStrategyRow).values(
                        [
                            _strategy_values(owner, search_id, rank, kept)
                            for rank, kept in enumerate(search.strategies)
                        ]
                    )
                )
            return _stored(row, search.strategies)

    async def tried(self, owner: str, symbol: str, frequency: Frequency) -> int:
        """Strategies the owner's searches of a market have tried between them."""
        async with self._database.transaction(owner) as session:
            total = await session.scalar(
                select(func.coalesce(func.sum(LaboratorySearchRow.tried), 0)).where(
                    LaboratorySearchRow.owner_id == owner,
                    LaboratorySearchRow.symbol == family_symbol(symbol),
                    LaboratorySearchRow.frequency == frequency.value,
                )
            )
        return int(total or 0)

    async def families(self, owner: str) -> tuple[SearchFamily, ...]:
        """Every market the owner has searched, from the most recently searched."""
        last = func.max(LaboratorySearchRow.recorded_at)
        statement = (
            select(
                LaboratorySearchRow.symbol,
                LaboratorySearchRow.frequency,
                func.count(),
                func.sum(LaboratorySearchRow.tried),
                last,
            )
            .where(LaboratorySearchRow.owner_id == owner)
            .group_by(LaboratorySearchRow.symbol, LaboratorySearchRow.frequency)
            .order_by(
                last.desc(),
                LaboratorySearchRow.symbol.desc(),
                LaboratorySearchRow.frequency.desc(),
            )
        )
        async with self._database.transaction(owner) as session:
            rows = (await session.execute(statement)).all()
        return tuple(
            SearchFamily(
                symbol=symbol,
                frequency=Frequency(frequency),
                searches=int(searches),
                tried=int(tried),
                last=recorded,
            )
            for symbol, frequency, searches, tried, recorded in rows
        )

    async def list(
        self,
        owner: str,
        *,
        symbol: str | None = None,
        frequency: Frequency | None = None,
        limit: int = SEARCHES_LISTED,
    ) -> tuple[StoredSearch, ...]:
        """The owner's most recent searches, newest first, of one market if given."""
        statement = select(LaboratorySearchRow).where(LaboratorySearchRow.owner_id == owner)
        if symbol is not None:
            statement = statement.where(LaboratorySearchRow.symbol == family_symbol(symbol))
        if frequency is not None:
            statement = statement.where(LaboratorySearchRow.frequency == frequency.value)
        statement = statement.order_by(
            LaboratorySearchRow.recorded_at.desc(), LaboratorySearchRow.id.desc()
        ).limit(limit)
        async with self._database.transaction(owner) as session:
            rows = tuple(await session.scalars(statement))
            kept = await _strategies_of(session, owner, (row.id for row in rows))
        return tuple(_stored(row, kept.get(row.id, ())) for row in rows)

    async def search(self, owner: str, search_id: UUID) -> StoredSearch:
        """One of the owner's searches, with the strategies it kept.

        Raises:
            RecordNotFoundError: The owner has no such search.
        """
        statement = select(LaboratorySearchRow).where(
            LaboratorySearchRow.owner_id == owner, LaboratorySearchRow.id == search_id
        )
        async with self._database.transaction(owner) as session:
            row = await session.scalar(statement)
            if row is None:
                raise RecordNotFoundError(f"No search {search_id}")
            kept = await _strategies_of(session, owner, (row.id,))
        return _stored(row, kept.get(row.id, ()))

    async def strategies(
        self,
        owner: str,
        *,
        symbol: str | None = None,
        frequency: Frequency | None = None,
        limit: int = STRATEGIES_LISTED,
    ) -> tuple[StoredStrategy, ...]:
        """The strategies the owner's searches kept, from the newest search, each best first."""
        statement = (
            select(LaboratoryStrategyRow, LaboratorySearchRow)
            .join(
                LaboratorySearchRow,
                (LaboratorySearchRow.id == LaboratoryStrategyRow.search_id)
                & (LaboratorySearchRow.owner_id == LaboratoryStrategyRow.owner_id),
            )
            .where(LaboratoryStrategyRow.owner_id == owner)
        )
        if symbol is not None:
            statement = statement.where(LaboratorySearchRow.symbol == family_symbol(symbol))
        if frequency is not None:
            statement = statement.where(LaboratorySearchRow.frequency == frequency.value)
        statement = statement.order_by(
            LaboratorySearchRow.recorded_at.desc(),
            LaboratorySearchRow.id.desc(),
            LaboratoryStrategyRow.rank,
        ).limit(limit)
        async with self._database.transaction(owner) as session:
            rows = (await session.execute(statement)).all()
        return tuple(_stored_strategy(strategy, search) for strategy, search in rows)

    async def strategy(self, owner: str, search_id: UUID, definition_hash: str) -> StoredStrategy:
        """One strategy a search kept."""
        statement = (
            select(LaboratoryStrategyRow, LaboratorySearchRow)
            .join(
                LaboratorySearchRow,
                (LaboratorySearchRow.id == LaboratoryStrategyRow.search_id)
                & (LaboratorySearchRow.owner_id == LaboratoryStrategyRow.owner_id),
            )
            .where(
                LaboratoryStrategyRow.owner_id == owner,
                LaboratoryStrategyRow.search_id == search_id,
                LaboratoryStrategyRow.definition_hash == definition_hash,
            )
        )
        async with self._database.transaction(owner) as session:
            found = (await session.execute(statement)).first()
        if found is None:
            raise RecordNotFoundError(f"No strategy {definition_hash} in search {search_id}")
        strategy, search = found
        return _stored_strategy(strategy, search)


def _values(search: SearchRecord) -> dict[str, object]:
    return {
        "symbol": search.symbol,
        "frequency": search.frequency.value,
        "first_bar": stored_bar(search.start),
        "holdout_bar": stored_bar(search.holdout_start),
        "last_bar": stored_bar(search.end),
        "preset": search.preset,
        "seed": search.seed,
        "direction": search.direction.value,
        "tried": search.tried,
        "prior_tried": search.prior_tried,
        "refused": search.refused,
        "gated": search.gated,
        "finalists": list(search.finalists),
    }


def _strategy_values(
    owner: str, search_id: UUID, rank: int, kept: KeptStrategy
) -> dict[str, object]:
    return {
        "search_id": search_id,
        "owner_id": owner,
        "rank": rank,
        "definition_hash": kept.definition_hash,
        "definition": kept.strategy.to_dict(),
        "standing": kept.standing.value,
        "fitness": kept.fitness,
        "score": kept.score,
        "holdout_sharpe": kept.holdout_sharpe,
        "holdout_return": kept.holdout_return,
        "holdout_trades": kept.holdout_trades,
    }


def _kept(row: LaboratoryStrategyRow) -> KeptStrategy:
    return KeptStrategy(
        strategy=StrategySpec.from_dict(row.definition),
        standing=Standing(row.standing),
        fitness=row.fitness,
        score=row.score,
        holdout_sharpe=row.holdout_sharpe,
        holdout_return=row.holdout_return,
        holdout_trades=row.holdout_trades,
    )


async def _strategies_of(
    session: AsyncSession, owner: str, search_ids: Iterable[UUID]
) -> dict[UUID, tuple[KeptStrategy, ...]]:
    """The strategies of these searches, each search's from its best."""
    ids = list(search_ids)
    if not ids:
        return {}
    rows = await session.scalars(
        select(LaboratoryStrategyRow)
        .where(LaboratoryStrategyRow.owner_id == owner, LaboratoryStrategyRow.search_id.in_(ids))
        .order_by(LaboratoryStrategyRow.search_id, LaboratoryStrategyRow.rank)
    )
    found: dict[UUID, list[KeptStrategy]] = {}
    for row in rows:
        found.setdefault(row.search_id, []).append(_kept(row))
    return {search_id: tuple(kept) for search_id, kept in found.items()}


def _stored_strategy(row: LaboratoryStrategyRow, search: LaboratorySearchRow) -> StoredStrategy:
    frequency = Frequency(search.frequency)
    return StoredStrategy(
        search_id=search.id,
        recorded_at=search.recorded_at,
        symbol=search.symbol,
        frequency=frequency,
        holdout_start=bar_label(search.holdout_bar, frequency),
        end=bar_label(search.last_bar, frequency),
        rank=row.rank,
        kept=_kept(row),
    )


def _stored(row: LaboratorySearchRow, strategies: tuple[KeptStrategy, ...] = ()) -> StoredSearch:
    frequency = Frequency(row.frequency)
    search = SearchRecord(
        symbol=row.symbol,
        frequency=frequency,
        start=bar_label(row.first_bar, frequency),
        end=bar_label(row.last_bar, frequency),
        holdout_start=bar_label(row.holdout_bar, frequency),
        preset=row.preset,
        seed=row.seed,
        direction=SearchDirection(row.direction),
        tried=row.tried,
        prior_tried=row.prior_tried,
        refused=row.refused,
        gated=row.gated,
        finalists=tuple(row.finalists),
        strategies=strategies,
    )
    return StoredSearch(id=row.id, search=search, recorded_at=row.recorded_at)
