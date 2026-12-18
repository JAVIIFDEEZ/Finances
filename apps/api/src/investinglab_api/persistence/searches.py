"""The Laboratory's searches on PostgreSQL (ADR-0076).

One table that only takes ``INSERT``: ``laboratory_searches``. Triggers refuse any change,
for every role, and row-level security keeps each owner's rows to them. A search's trials are
the sum of its family's rows, read in the same database the next search is recorded in.

Its bars are stored as their labels in UTC without a time zone and read back as the domain
labels them (ADR-0007).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import func, insert, select

from investinglab.analytics.search import SearchDirection
from investinglab.domain.laboratory import SearchRecord, family_symbol
from investinglab.domain.time import Frequency
from investinglab.ports import SEARCHES_LISTED, SearchFamily, StoredSearch
from investinglab_api.persistence.labels import bar_label, stored_bar
from investinglab_api.persistence.models import LaboratorySearchRow

if TYPE_CHECKING:
    from collections.abc import Callable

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
        """Keep a search that has ended."""
        statement = (
            insert(LaboratorySearchRow)
            .values(id=uuid4(), owner_id=owner, recorded_at=self._clock(), **_values(search))
            .returning(LaboratorySearchRow)
        )
        async with self._database.transaction(owner) as session:
            row = await session.scalar(statement)
            if row is None:  # pragma: no cover - an INSERT … RETURNING returns its row
                raise RuntimeError("The search was not recorded")
            return _stored(row)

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
            rows = await session.scalars(statement)
            return tuple(_stored(row) for row in rows)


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


def _stored(row: LaboratorySearchRow) -> StoredSearch:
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
    )
    return StoredSearch(id=row.id, search=search, recorded_at=row.recorded_at)
