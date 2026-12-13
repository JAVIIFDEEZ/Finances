"""The markets the Laboratory watches, on PostgreSQL, with their nights on the queue (ADR-0077).

A watch and its next night are written in one transaction, and so is a night: its search (a
job and its place in the queue), the note on the watch and the next night. The next night
waits in Procrastinate's queue with a lock per watch, so there is never more than one.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from investinglab.domain.errors import DomainError
from investinglab.domain.laboratory import family_symbol
from investinglab.domain.time import Frequency
from investinglab.ports import (
    NIGHT_JOB_KIND,
    WATCH_STREAM,
    Firing,
    JobStatus,
    RecordNotFoundError,
    Watch,
    check_watch,
)
from investinglab_api.persistence.audit import append_entry
from investinglab_api.persistence.jobs import SqlJobRepository
from investinglab_api.persistence.models import JobRow, LaboratoryWatchRow
from investinglab_api.persistence.queue import REOPTIMIZE, WATCHES, watch_lock

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from procrastinate import App
    from sqlalchemy.ext.asyncio import AsyncSession

    from investinglab.ports import Job, JsonValue
    from investinglab_api.persistence.database import Database

__all__ = ["SqlWatchStore"]


def _now() -> datetime:
    return datetime.now(UTC)


def _watch(row: LaboratoryWatchRow) -> Watch:
    return Watch(
        id=row.id,
        symbol=row.symbol,
        frequency=Frequency(row.frequency),
        parameters=row.parameters,
        created_at=row.created_at,
        updated_at=row.updated_at,
        next_night=row.next_night,
        last_night=row.last_night,
        last_job=row.last_job_id,
        nights=row.nights,
        skipped=row.skipped,
    )


class SqlWatchStore:
    """:class:`investinglab.ports.WatchStore` on ``laboratory_watches`` and the jobs' queue.

    Args:
        database: Where the watches and the jobs are.
        queue: Procrastinate's application: each night's search is queued as a job, and each
            next night as a task (only its task configuration is used, never its pool).
        clock: Current time (injectable for tests).
    """

    def __init__(
        self, database: Database, queue: App, clock: Callable[[], datetime] = _now
    ) -> None:
        self._database = database
        self._queue = queue
        self._clock = clock
        self._jobs = SqlJobRepository(database, queue, clock)

    async def _arm(self, session: AsyncSession, owner: str, watch: UUID, at: datetime) -> None:
        """Queue the watch's next night at ``at``, unless one already waits.

        The attempt runs in a savepoint: a night already waiting leaves the transaction as it
        was, ready for the rest of its work.
        """
        connection = await session.connection()
        raw = (await connection.get_raw_connection()).driver_connection
        if raw is None:  # pragma: no cover - an open connection always has its driver's
            msg = "The session's connection has no psycopg connection under it."
            raise RuntimeError(msg)
        deferrer = self._queue.configure_task(
            REOPTIMIZE,
            queue=WATCHES,
            schedule_at=at,
            queueing_lock=watch_lock(watch),
            connection=raw,
        )
        try:
            async with raw.transaction():  # inside the open transaction: a savepoint
                await deferrer.defer_async(owner_id=owner, watch_id=str(watch))
        except AlreadyEnqueued:
            return

    async def _audit(self, session: AsyncSession, owner: str, kind: str, watch: Watch) -> None:
        payload: dict[str, JsonValue] = {
            "id": str(watch.id),
            "symbol": watch.symbol,
            "frequency": watch.frequency.value,
        }
        if kind != "watch.removed":
            payload["parameters"] = dict(watch.parameters)
        await append_entry(session, WATCH_STREAM, kind, payload, owner_id=owner, clock=self._clock)

    async def _row(
        self, session: AsyncSession, owner: str, watch: UUID
    ) -> LaboratoryWatchRow | None:
        return await session.scalar(
            select(LaboratoryWatchRow)
            .where(LaboratoryWatchRow.owner_id == owner, LaboratoryWatchRow.id == watch)
            .with_for_update()
        )

    async def watch(
        self,
        owner: str,
        symbol: str,
        frequency: Frequency,
        parameters: Mapping[str, JsonValue],
        *,
        first_night: datetime,
    ) -> tuple[Watch, bool]:
        """Keep a watch and arm its night; the same market again keeps its night."""
        check_watch(parameters)
        now = self._clock()
        family = family_symbol(symbol)
        values: dict[str, Any] = {
            "id": uuid4(),
            "owner_id": owner,
            "symbol": family,
            "frequency": frequency.value,
            "parameters": dict(parameters),
            "created_at": now,
            "updated_at": now,
            "next_night": first_night,
            "nights": 0,
            "skipped": 0,
        }
        statement = (
            insert(LaboratoryWatchRow)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["owner_id", "symbol", "frequency"])
            .returning(LaboratoryWatchRow.id)
        )
        async with self._database.transaction(owner) as session:
            created = await session.scalar(statement) is not None
            row = await session.scalar(
                select(LaboratoryWatchRow)
                .where(
                    LaboratoryWatchRow.owner_id == owner,
                    LaboratoryWatchRow.symbol == family,
                    LaboratoryWatchRow.frequency == frequency.value,
                )
                .with_for_update()
            )
            if row is None:  # pragma: no cover - inserted or in conflict: it is there
                raise RecordNotFoundError("The watch that conflicted is gone")
            if not created:
                row.parameters = dict(parameters)
                row.updated_at = now
                await session.flush()
            watch = _watch(row)
            await self._arm(session, owner, watch.id, watch.next_night)
            await self._audit(
                session, owner, "watch.created" if created else "watch.changed", watch
            )
        return watch, created

    async def get(self, owner: str, watch_id: UUID) -> Watch:
        """One watch of the owner."""
        async with self._database.transaction(owner) as session:
            row = await session.scalar(
                select(LaboratoryWatchRow).where(
                    LaboratoryWatchRow.owner_id == owner, LaboratoryWatchRow.id == watch_id
                )
            )
            if row is None:
                raise RecordNotFoundError(f"No watch {watch_id}")
            return _watch(row)

    async def list(self, owner: str) -> tuple[Watch, ...]:
        """Every watch of the owner, the first watched first."""
        async with self._database.transaction(owner) as session:
            rows = await session.scalars(
                select(LaboratoryWatchRow)
                .where(LaboratoryWatchRow.owner_id == owner)
                .order_by(LaboratoryWatchRow.created_at, LaboratoryWatchRow.id)
            )
            return tuple(_watch(row) for row in rows)

    async def remove(self, owner: str, watch_id: UUID) -> None:
        """Delete a watch; its night, if one waits, finds nothing and ends."""
        async with self._database.transaction(owner) as session:
            row = await self._row(session, owner, watch_id)
            if row is None:
                raise RecordNotFoundError(f"No watch {watch_id}")
            watch = _watch(row)
            await session.delete(row)
            await self._audit(session, owner, "watch.removed", watch)

    async def fire(
        self, owner: str, watch_id: UUID, *, seed: int, next_night: datetime
    ) -> Firing | None:
        """One night: its search (or a skip), the note on the watch and the next night."""
        if seed < 0:
            raise DomainError(f"A seed cannot be negative, got {seed}")
        async with self._database.transaction(owner) as session:
            row = await self._row(session, owner, watch_id)
            if row is None:
                return None
            parameters = _watch(row).search(seed)
            job: Job | None = None
            if row.last_job_id is not None and not await _finished(session, owner, row.last_job_id):
                row.skipped += 1
            else:
                job = await self._jobs.submit_in(session, owner, NIGHT_JOB_KIND, parameters)
                row.last_night = self._clock()
                row.last_job_id = job.id
                row.nights += 1
            row.next_night = next_night
            await session.flush()
            await self._arm(session, owner, row.id, next_night)
            return Firing(_watch(row), job)


async def _finished(session: AsyncSession, owner: str, job: UUID) -> bool:
    """Whether a job has finished; one that no longer exists has (only finished ones go)."""
    status = await session.scalar(
        select(JobRow.status).where(JobRow.owner_id == owner, JobRow.id == job)
    )
    return status is None or JobStatus(status).finished
