"""The calls of the direction model and their outcomes on PostgreSQL (ADR-0071).

Two tables that only take ``INSERT``: ``prediction_calls`` and ``prediction_outcomes``.
Triggers refuse any change, for every role, and row-level security keeps each owner's rows
to them. Keeping a call twice is one ``INSERT … ON CONFLICT DO NOTHING`` on its key; an
outcome is the same on its call.

The resolution of an owner's pending calls is a task in Procrastinate's queue
(:data:`~investinglab_api.persistence.queue.RESOLVE_PREDICTIONS`), scheduled for its moment.
A new call schedules it in the same transaction that keeps it. Its queueing lock is the owner
and the moment, so asking twice for the same moment queues one task.

A bar is stored as its label in UTC without a time zone, and read back as the domain labels
it (ADR-0007): an intraday bar with its time zone (UTC), a longer one as its session.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from investinglab.analytics.conformal import PredictionSet
from investinglab.analytics.direction import Call, Verdict
from investinglab.domain.predictions import PredictionRecord, Resolution, Status
from investinglab.domain.time import Frequency
from investinglab.ports import OutcomeExistsError, RecordNotFoundError, StoredCall
from investinglab_api.persistence.models import PredictionCallRow, PredictionOutcomeRow
from investinglab_api.persistence.queue import PREDICTIONS_QUEUE, RESOLVE_PREDICTIONS

if TYPE_CHECKING:
    from collections.abc import Callable

    from procrastinate import App
    from sqlalchemy.ext.asyncio import AsyncSession

    from investinglab_api.persistence.database import Database

__all__ = ["SqlPredictionStore"]

_KEY = (
    PredictionCallRow.owner_id,
    PredictionCallRow.symbol,
    PredictionCallRow.frequency,
    PredictionCallRow.horizon,
    PredictionCallRow.model,
    PredictionCallRow.bar,
)


def _now() -> datetime:
    return datetime.now(UTC)


class SqlPredictionStore:
    """:class:`investinglab.ports.PredictionStore` on two append-only tables.

    Args:
        database: Where the calls are.
        queue: Procrastinate's application, to schedule their resolution; only its task
            configuration is used, never its connection pool. Without it nothing can be
            scheduled.
        clock: Current time (injectable for tests).
    """

    def __init__(
        self,
        database: Database,
        clock: Callable[[], datetime] = _now,
        *,
        queue: App | None = None,
    ) -> None:
        self._database = database
        self._clock = clock
        self._queue = queue

    async def _schedule(self, session: AsyncSession, owner: str, at: datetime) -> None:
        """Queue the resolution on this transaction's own connection, once per moment."""
        from procrastinate.exceptions import AlreadyEnqueued  # noqa: PLC0415 - as queue_app

        if self._queue is None:
            raise ValueError("this store has no queue to schedule resolutions on")
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("a moment to resolve at must have a time zone")
        moment = at.astimezone(UTC)
        connection = await session.connection()
        raw = (await connection.get_raw_connection()).driver_connection
        if raw is None:  # pragma: no cover - a connection just checked out has its driver's
            raise RuntimeError("the database connection has no driver connection")
        deferrer = self._queue.configure_task(
            RESOLVE_PREDICTIONS,
            queue=PREDICTIONS_QUEUE,
            connection=raw,
            schedule_at=moment,
            queueing_lock=f"{RESOLVE_PREDICTIONS}:{owner}:{moment.isoformat()}",
        )
        try:
            # A savepoint on the driver's own connection: a refused lock must not undo the
            # rest of the transaction (SQLAlchemy's does not see the driver's error).
            async with raw.transaction():
                await deferrer.defer_async(owner_id=owner)
        except AlreadyEnqueued:
            return

    async def schedule(self, owner: str, at: datetime) -> None:
        """Have the owner's pending calls resolved at ``at``."""
        async with self._database.transaction(owner) as session:
            await self._schedule(session, owner, at)

    async def record(
        self, owner: str, record: PredictionRecord, *, resolve_at: datetime | None = None
    ) -> tuple[StoredCall, bool]:
        """Keep a call; the same bar, model and horizon again returns the first one."""
        values = _call_values(record)
        statement = (
            insert(PredictionCallRow)
            .values(id=uuid4(), owner_id=owner, recorded_at=self._clock(), **values)
            .on_conflict_do_nothing(index_elements=list(_KEY))
            .returning(PredictionCallRow)
        )
        async with self._database.transaction(owner) as session:
            created = await session.scalar(statement)
            if created is not None:
                if resolve_at is not None:
                    await self._schedule(session, owner, resolve_at)
                return _stored(created), True
            first = await session.scalar(
                select(PredictionCallRow).where(
                    PredictionCallRow.owner_id == owner,
                    PredictionCallRow.symbol == record.symbol,
                    PredictionCallRow.frequency == record.frequency.value,
                    PredictionCallRow.horizon == record.horizon,
                    PredictionCallRow.model == record.model,
                    PredictionCallRow.bar == values["bar"],
                )
            )
            if first is None:  # pragma: no cover - the conflict means it is there
                raise RecordNotFoundError("The call that conflicted is gone")
            return _stored(first), False

    async def settle(self, owner: str, call: UUID, resolution: Resolution) -> None:
        """Keep the final outcome of a call."""
        if resolution.status is Status.PENDING:
            raise ValueError("a pending resolution is not an outcome")
        async with self._database.transaction(owner) as session:
            known = await session.scalar(
                select(PredictionCallRow.id).where(
                    PredictionCallRow.owner_id == owner, PredictionCallRow.id == call
                )
            )
            if known is None:
                raise RecordNotFoundError(f"No prediction {call}")
            kept = await session.scalar(
                insert(PredictionOutcomeRow)
                .values(
                    call_id=call,
                    owner_id=owner,
                    status=resolution.status.value,
                    target=None if resolution.target is None else _naive(resolution.target),
                    start_close=resolution.start,
                    end_close=resolution.end,
                    revised=resolution.revised,
                    settled_at=self._clock(),
                )
                .on_conflict_do_nothing(index_elements=[PredictionOutcomeRow.call_id])
                .returning(PredictionOutcomeRow.call_id)
            )
            if kept is None:
                raise OutcomeExistsError(f"Prediction {call} already has its outcome")

    async def pending(self, owner: str, *, limit: int = 500) -> tuple[StoredCall, ...]:
        """Calls without an outcome, from the oldest bar called."""
        query = (
            select(PredictionCallRow)
            .outerjoin(PredictionOutcomeRow, PredictionOutcomeRow.call_id == PredictionCallRow.id)
            .where(PredictionCallRow.owner_id == owner, PredictionOutcomeRow.call_id.is_(None))
            .order_by(PredictionCallRow.bar, PredictionCallRow.recorded_at, PredictionCallRow.id)
            .limit(limit)
        )
        async with self._database.transaction(owner) as session:
            return tuple(_stored(row) for row in await session.scalars(query))

    async def history(
        self, owner: str, *, symbol: str | None = None
    ) -> tuple[tuple[StoredCall, Resolution], ...]:
        """Every call with its outcome (pending without one), in the order they were made."""
        query = (
            select(PredictionCallRow, PredictionOutcomeRow)
            .outerjoin(PredictionOutcomeRow, PredictionOutcomeRow.call_id == PredictionCallRow.id)
            .where(PredictionCallRow.owner_id == owner)
            .order_by(
                PredictionCallRow.made_at, PredictionCallRow.recorded_at, PredictionCallRow.id
            )
        )
        if symbol is not None:
            query = query.where(PredictionCallRow.symbol == symbol)
        async with self._database.transaction(owner) as session:
            rows = (await session.execute(query)).all()
        return tuple((_stored(call), _resolution(call, outcome)) for call, outcome in rows)


def _call_values(record: PredictionRecord) -> dict[str, object]:
    """The columns of a call."""
    found = record.prediction_set
    return {
        "symbol": record.symbol,
        "frequency": record.frequency.value,
        "horizon": record.horizon,
        "model": record.model,
        "bar": _naive(record.bar),
        "close": record.close,
        "call": record.call.value,
        "probability": record.probability,
        "verdict": record.verdict.value,
        "promised": record.promised,
        "made_at": record.made_at,
        "continuous": record.continuous,
        "set_up": None if found is None else found.up,
        "set_down": None if found is None else found.down,
        "alpha": record.alpha,
    }


def _stored(row: PredictionCallRow) -> StoredCall:
    """The call a row holds."""
    frequency = Frequency(row.frequency)
    found = (
        None
        if row.set_up is None or row.set_down is None
        else PredictionSet(up=row.set_up, down=row.set_down)
    )
    record = PredictionRecord(
        symbol=row.symbol,
        frequency=frequency,
        horizon=row.horizon,
        bar=_label(row.bar, frequency),
        close=row.close,
        call=Call(row.call),
        probability=row.probability,
        verdict=Verdict(row.verdict),
        promised=row.promised,
        made_at=row.made_at,
        continuous=row.continuous,
        prediction_set=found,
        alpha=row.alpha,
        model=row.model,
    )
    return StoredCall(row.id, record, row.recorded_at)


def _resolution(call: PredictionCallRow, row: PredictionOutcomeRow | None) -> Resolution:
    """The outcome a row holds; pending without one."""
    if row is None:
        return Resolution(Status.PENDING)
    frequency = Frequency(call.frequency)
    return Resolution(
        Status(row.status),
        target=None if row.target is None else _label(row.target, frequency),
        start=row.start_close,
        end=row.end_close,
        revised=row.revised,
    )


def _naive(bar: pd.Timestamp) -> datetime:
    """A bar label in UTC, without its time zone."""
    stamp = bar.tz_convert(UTC).tz_localize(None) if bar.tzinfo is not None else bar
    found: datetime = stamp.to_pydatetime()
    return found


def _label(stored: datetime, frequency: Frequency) -> pd.Timestamp:
    """A stored bar as the domain labels it: with its time zone if intraday (ADR-0007)."""
    stamp = pd.Timestamp(stored)
    return stamp.tz_localize(UTC) if frequency.is_intraday else stamp
