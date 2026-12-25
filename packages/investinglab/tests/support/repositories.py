"""In-memory repositories: the reference behaviour the relational ones must match.

They hold everything in dictionaries, so they are for tests and for trying the use cases
without a database. Both pass the same contract tests as the SQL implementations.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pandas as pd

from investinglab.domain.heartbeat import SourceHeartbeat, SourceStatus
from investinglab.domain.laboratory import family_symbol
from investinglab.domain.predictions import PredictionRecord, Resolution, Status
from investinglab.ports import (
    JOB_STREAM,
    NIGHT_JOB_KIND,
    PAUSED,
    SEARCHES_LISTED,
    STRATEGIES_LISTED,
    WATCH_STREAM,
    ChainReport,
    DuplicateNameError,
    Firing,
    Job,
    JobError,
    JobStateError,
    JobStatus,
    LogEntry,
    OutcomeExistsError,
    Page,
    PortfolioSpec,
    RecordNotFoundError,
    SearchFamily,
    Stored,
    StoredCall,
    StoredIncubation,
    StoredPortfolioIncubation,
    StoredSearch,
    StoredStrategy,
    VersionConflictError,
    Watch,
    canonical_json,
    check_submission,
    check_watch,
    decode_cursor,
    encode_cursor,
    job_outcome,
    verify_chain,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from investinglab.domain.incubation import IncubationPlan
    from investinglab.domain.laboratory import SearchRecord
    from investinglab.domain.portfolio_incubation import PortfolioIncubationPlan
    from investinglab.domain.time import Frequency
    from investinglab.ports import JsonValue

__all__ = [
    "JOB_STREAM",
    "PORTFOLIO_STREAM",
    "InMemoryAuditLog",
    "InMemoryHeartbeatStore",
    "InMemoryIncubationStore",
    "InMemoryJobRepository",
    "InMemoryPortfolioIncubationStore",
    "InMemoryPortfolioRepository",
    "InMemoryPredictionStore",
    "InMemorySearchRegistry",
    "InMemoryWatchStore",
]

PORTFOLIO_STREAM = "portfolios"


def _now() -> datetime:
    return datetime.now(UTC)


class InMemoryAuditLog:
    """Hash-chained streams kept in memory."""

    def __init__(self, clock: Callable[[], datetime] = _now) -> None:
        self._clock = clock
        self.streams: dict[str, list[LogEntry]] = {}

    async def append(
        self,
        stream: str,
        kind: str,
        payload: Mapping[str, JsonValue],
        *,
        owner_id: str | None = None,
    ) -> LogEntry:
        entries = self.streams.setdefault(stream, [])
        entry = LogEntry.chained(
            entries[-1] if entries else None,
            stream=stream,
            recorded_at=self._clock(),
            owner_id=owner_id,
            kind=kind,
            payload=payload,
        )
        entries.append(entry)
        return entry

    async def read(self, stream: str, *, after: int = 0, limit: int = 1_000) -> list[LogEntry]:
        entries = [e for e in self.streams.get(stream, []) if e.sequence > after]
        return entries[:limit]

    async def verify(self, stream: str) -> ChainReport:
        return verify_chain(stream, self.streams.get(stream, []))


class InMemoryPortfolioRepository:
    """Saved portfolios kept in memory, with the audit trail of every change."""

    def __init__(
        self, audit: InMemoryAuditLog | None = None, clock: Callable[[], datetime] = _now
    ) -> None:
        self._clock = clock
        self.audit = audit or InMemoryAuditLog(clock)
        self._records: dict[UUID, Stored[PortfolioSpec]] = {}

    def _owned(self, owner: str, portfolio_id: UUID) -> Stored[PortfolioSpec]:
        record = self._records.get(portfolio_id)
        if record is None or record.owner_id != owner:
            raise RecordNotFoundError(f"No portfolio {portfolio_id}")
        return record

    def _check_name(self, owner: str, name: str, *, ignore: UUID | None = None) -> None:
        for record in self._records.values():
            if record.owner_id == owner and record.value.name == name and record.id != ignore:
                raise DuplicateNameError(f"A portfolio named {name!r} already exists")

    async def _log(self, kind: str, record: Stored[PortfolioSpec]) -> None:
        payload: dict[str, JsonValue] = {
            "id": str(record.id),
            "name": record.value.name,
            "version": record.version,
        }
        await self.audit.append(
            PORTFOLIO_STREAM, f"portfolio.{kind}", payload, owner_id=record.owner_id
        )

    async def add(self, owner: str, spec: PortfolioSpec) -> Stored[PortfolioSpec]:
        self._check_name(owner, spec.name)
        now = self._clock()
        record = Stored(uuid4(), owner, 1, now, now, spec)
        self._records[record.id] = record
        await self._log("created", record)
        return record

    async def get(self, owner: str, portfolio_id: UUID) -> Stored[PortfolioSpec]:
        return self._owned(owner, portfolio_id)

    async def list(
        self, owner: str, *, limit: int = 50, cursor: str | None = None
    ) -> Page[Stored[PortfolioSpec]]:
        records = sorted(
            (r for r in self._records.values() if r.owner_id == owner),
            key=lambda r: (r.updated_at, r.id),
            reverse=True,
        )
        if cursor is not None:
            position = decode_cursor(cursor)
            records = [r for r in records if (r.updated_at, r.id) < position]
        page = records[:limit]
        more = len(records) > limit
        last = page[-1] if page else None
        next_cursor = encode_cursor(last.updated_at, last.id) if more and last else None
        return Page(tuple(page), next_cursor)

    async def replace(
        self, owner: str, portfolio_id: UUID, spec: PortfolioSpec, *, expected_version: int
    ) -> Stored[PortfolioSpec]:
        current = self._owned(owner, portfolio_id)
        if current.version != expected_version:
            raise VersionConflictError(current.version)
        self._check_name(owner, spec.name, ignore=portfolio_id)
        record = Stored(
            current.id, owner, current.version + 1, current.created_at, self._clock(), spec
        )
        self._records[record.id] = record
        await self._log("replaced", record)
        return record

    async def remove(self, owner: str, portfolio_id: UUID, *, expected_version: int) -> None:
        current = self._owned(owner, portfolio_id)
        if current.version != expected_version:
            raise VersionConflictError(current.version)
        del self._records[portfolio_id]
        await self._log("removed", current)


class InMemoryJobRepository:
    """Jobs kept in memory; :attr:`queue` is what the workers would take, in order."""

    def __init__(
        self, audit: InMemoryAuditLog | None = None, clock: Callable[[], datetime] = _now
    ) -> None:
        self._clock = clock
        self.audit = audit or InMemoryAuditLog(clock)
        self._jobs: dict[UUID, Job] = {}
        self.queue: list[tuple[str, UUID]] = []

    def _owned(self, owner: str, job_id: UUID) -> Job:
        job = self._jobs.get(job_id)
        if job is None or job.owner_id != owner:
            raise RecordNotFoundError(f"No job {job_id}")
        return job

    def _running(self, owner: str, job_id: UUID) -> Job:
        job = self._owned(owner, job_id)
        if job.status is not JobStatus.RUNNING:
            raise JobStateError(f"Job {job_id} is {job.status}, not running", job.status)
        return job

    async def _finish(self, job: Job) -> Job:
        job = replace(job, stage=None)  # a finished job is doing nothing
        self._jobs[job.id] = job
        await self.audit.append(
            JOB_STREAM, f"job.{job.status}", job_outcome(job), owner_id=job.owner_id
        )
        return job

    async def submit(self, owner: str, kind: str, parameters: Mapping[str, JsonValue]) -> Job:
        check_submission(kind, parameters)
        job = Job(uuid4(), owner, kind, JobStatus.QUEUED, dict(parameters), self._clock())
        self._jobs[job.id] = job
        self.queue.append((owner, job.id))
        await self.audit.append(
            JOB_STREAM, "job.submitted", {"id": str(job.id), "kind": kind}, owner_id=owner
        )
        return job

    async def get(self, owner: str, job_id: UUID) -> Job:
        return self._owned(owner, job_id)

    async def list(self, owner: str, *, limit: int = 50, cursor: str | None = None) -> Page[Job]:
        jobs = sorted(
            (job for job in self._jobs.values() if job.owner_id == owner),
            key=lambda job: (job.created_at, job.id),
            reverse=True,
        )
        if cursor is not None:
            position = decode_cursor(cursor)
            jobs = [job for job in jobs if (job.created_at, job.id) < position]
        page = jobs[:limit]
        last = page[-1] if page else None
        more = len(jobs) > limit
        return Page(tuple(page), encode_cursor(last.created_at, last.id) if more and last else None)

    async def cancel(self, owner: str, job_id: UUID) -> Job:
        job = self._owned(owner, job_id)
        if job.status.finished:
            raise JobStateError(f"Job {job_id} has already finished ({job.status})", job.status)
        if job.status is JobStatus.RUNNING:
            job = replace(job, cancel_requested=True)
            self._jobs[job_id] = job
            return job
        return await self._finish(
            replace(job, status=JobStatus.CANCELLED, finished_at=self._clock())
        )

    async def remove(self, owner: str, job_id: UUID) -> None:
        job = self._owned(owner, job_id)
        if not job.status.finished:
            raise JobStateError(f"Job {job_id} is {job.status}: cancel it first", job.status)
        del self._jobs[job_id]
        await self.audit.append(JOB_STREAM, "job.removed", {"id": str(job_id)}, owner_id=owner)

    async def start(self, owner: str, job_id: UUID) -> Job | None:
        job = self._jobs.get(job_id)
        if job is None or job.owner_id != owner or job.status.finished:
            return None
        job = replace(
            job, status=JobStatus.RUNNING, started_at=self._clock(), attempts=job.attempts + 1
        )
        self._jobs[job_id] = job
        return job

    async def report(
        self, owner: str, job_id: UUID, *, progress: float | None, stage: str | None
    ) -> bool:
        job = self._jobs.get(job_id)
        if job is None or job.owner_id != owner or job.status is not JobStatus.RUNNING:
            return False
        job = replace(job, progress=progress, stage=stage)
        self._jobs[job_id] = job
        return job.cancel_requested

    async def succeed(self, owner: str, job_id: UUID, result: JsonValue) -> Job:
        job = self._running(owner, job_id)
        canonical_json({"result": result})  # plain JSON, or ValueError
        return await self._finish(
            replace(
                job,
                status=JobStatus.SUCCEEDED,
                result=result,
                progress=1.0,
                finished_at=self._clock(),
            )
        )

    async def fail(self, owner: str, job_id: UUID, error: JobError) -> Job:
        job = self._running(owner, job_id)
        return await self._finish(
            replace(job, status=JobStatus.FAILED, error=error, finished_at=self._clock())
        )

    async def stopped(self, owner: str, job_id: UUID) -> Job:
        job = self._running(owner, job_id)
        return await self._finish(
            replace(job, status=JobStatus.CANCELLED, finished_at=self._clock())
        )

    async def release(self, owner: str, job_id: UUID) -> Job | None:
        job = self._jobs.get(job_id)
        if job is None or job.owner_id != owner or job.status is not JobStatus.RUNNING:
            return None
        if job.cancel_requested:
            return await self.stopped(owner, job_id)
        job = replace(
            job,
            status=JobStatus.QUEUED,
            started_at=None,
            progress=None,
            stage=PAUSED,
            attempts=max(job.attempts - 1, 0),
        )
        self._jobs[job_id] = job
        self.queue.append((owner, job_id))
        await self.audit.append(
            JOB_STREAM, "job.released", {"id": str(job_id), "kind": job.kind}, owner_id=owner
        )
        return job


class InMemoryHeartbeatStore:
    """The status of each data source, kept in memory."""

    def __init__(self) -> None:
        self._statuses: dict[str, SourceStatus] = {}

    async def record(self, heartbeat: SourceHeartbeat) -> SourceStatus:
        known = self._statuses.get(heartbeat.provider)
        status = SourceStatus.first(heartbeat) if known is None else known.after(heartbeat)
        self._statuses[heartbeat.provider] = status
        return status

    async def statuses(self) -> tuple[SourceStatus, ...]:
        return tuple(self._statuses[name] for name in sorted(self._statuses))


class InMemoryPredictionStore:
    """The calls of each owner and their outcomes, kept in memory and never changed."""

    def __init__(self, clock: Callable[[], datetime] = _now) -> None:
        self._clock = clock
        self._calls: dict[str, list[StoredCall]] = {}
        self._outcomes: dict[tuple[str, UUID], Resolution] = {}

    async def record(self, owner: str, record: PredictionRecord) -> tuple[StoredCall, bool]:
        calls = self._calls.setdefault(owner, [])
        for stored in calls:
            if stored.record.key == record.key:
                return stored, False
        stored = StoredCall(uuid4(), record, self._clock())
        calls.append(stored)
        return stored, True

    async def settle(self, owner: str, call: UUID, resolution: Resolution) -> None:
        if resolution.status is Status.PENDING:
            raise ValueError("a pending resolution is not an outcome")
        if not any(stored.id == call for stored in self._calls.get(owner, [])):
            raise RecordNotFoundError(f"No prediction {call}")
        if (owner, call) in self._outcomes:
            raise OutcomeExistsError(f"Prediction {call} already has its outcome")
        self._outcomes[owner, call] = resolution

    async def pending(self, owner: str, *, limit: int = 500) -> tuple[StoredCall, ...]:
        waiting = [
            stored
            for stored in self._calls.get(owner, [])
            if (owner, stored.id) not in self._outcomes
        ]
        waiting.sort(key=lambda stored: (_instant(stored.record.bar), stored.recorded_at))
        return tuple(waiting[:limit])

    async def history(
        self, owner: str, *, symbol: str | None = None
    ) -> tuple[tuple[StoredCall, Resolution], ...]:
        calls = [
            stored
            for stored in self._calls.get(owner, [])
            if symbol is None or stored.record.symbol == symbol
        ]
        calls.sort(key=lambda stored: (stored.record.made_at, stored.recorded_at))
        return tuple(
            (stored, self._outcomes.get((owner, stored.id), Resolution(Status.PENDING)))
            for stored in calls
        )


class InMemoryIncubationStore:
    """The strategies each owner incubates, kept in memory and never changed."""

    def __init__(self, clock: Callable[[], datetime] = _now) -> None:
        self._clock = clock
        self._incubations: dict[str, list[StoredIncubation]] = {}

    async def fix(self, owner: str, plan: IncubationPlan) -> tuple[StoredIncubation, bool]:
        kept = self._incubations.setdefault(owner, [])
        for stored in kept:
            if _incubation_key(stored.plan) == _incubation_key(plan):
                return stored, False
        stored = StoredIncubation(uuid4(), plan, self._clock())
        kept.append(stored)
        return stored, True

    async def get(self, owner: str, incubation_id: UUID) -> StoredIncubation:
        for stored in self._incubations.get(owner, []):
            if stored.id == incubation_id:
                return stored
        raise RecordNotFoundError(f"No incubation {incubation_id}")

    async def list(self, owner: str) -> tuple[StoredIncubation, ...]:
        kept = self._incubations.get(owner, [])
        return tuple(sorted(kept, key=lambda stored: (stored.fixed_at, stored.id), reverse=True))


class InMemoryPortfolioIncubationStore:
    """The portfolios each owner incubates, kept in memory and never changed."""

    def __init__(self, clock: Callable[[], datetime] = _now) -> None:
        self._clock = clock
        self._portfolios: dict[str, list[StoredPortfolioIncubation]] = {}

    async def fix(
        self, owner: str, plan: PortfolioIncubationPlan
    ) -> tuple[StoredPortfolioIncubation, bool]:
        kept = self._portfolios.setdefault(owner, [])
        for stored in kept:
            if stored.plan.definition_hash == plan.definition_hash:
                return stored, False
        stored = StoredPortfolioIncubation(uuid4(), plan, self._clock())
        kept.append(stored)
        return stored, True

    async def get(self, owner: str, portfolio_id: UUID) -> StoredPortfolioIncubation:
        for stored in self._portfolios.get(owner, []):
            if stored.id == portfolio_id:
                return stored
        raise RecordNotFoundError(f"No portfolio incubation {portfolio_id}")

    async def list(self, owner: str) -> tuple[StoredPortfolioIncubation, ...]:
        kept = self._portfolios.get(owner, [])
        return tuple(sorted(kept, key=lambda stored: (stored.fixed_at, stored.id), reverse=True))


class InMemorySearchRegistry:
    """The Laboratory searches of each owner, kept in memory and never changed."""

    def __init__(self, clock: Callable[[], datetime] = _now) -> None:
        self._clock = clock
        self._searches: dict[str, list[StoredSearch]] = {}

    async def record(self, owner: str, search: SearchRecord) -> StoredSearch:
        stored = StoredSearch(uuid4(), search, self._clock())
        self._searches.setdefault(owner, []).append(stored)
        return stored

    async def tried(self, owner: str, symbol: str, frequency: Frequency) -> int:
        return sum(stored.search.tried for stored in self._family(owner, symbol, frequency))

    async def families(self, owner: str) -> tuple[SearchFamily, ...]:
        keys = {(s.search.symbol, s.search.frequency) for s in self._searches.get(owner, [])}
        found = []
        for symbol, frequency in keys:
            kept = self._family(owner, symbol, frequency)
            found.append(
                SearchFamily(
                    symbol=symbol,
                    frequency=frequency,
                    searches=len(kept),
                    tried=sum(stored.search.tried for stored in kept),
                    last=max(stored.recorded_at for stored in kept),
                )
            )
        return tuple(sorted(found, key=lambda f: (f.last, f.symbol, f.frequency), reverse=True))

    async def list(
        self,
        owner: str,
        *,
        symbol: str | None = None,
        frequency: Frequency | None = None,
        limit: int = SEARCHES_LISTED,
    ) -> tuple[StoredSearch, ...]:
        kept = sorted(
            (
                stored
                for stored in self._searches.get(owner, [])
                if (symbol is None or stored.search.symbol == family_symbol(symbol))
                and (frequency is None or stored.search.frequency == frequency)
            ),
            key=lambda stored: (stored.recorded_at, stored.id),
            reverse=True,
        )
        return tuple(kept[:limit])

    async def strategies(
        self,
        owner: str,
        *,
        symbol: str | None = None,
        frequency: Frequency | None = None,
        limit: int = STRATEGIES_LISTED,
    ) -> tuple[StoredStrategy, ...]:
        searches = await self.list(owner, symbol=symbol, frequency=frequency, limit=10**9)
        found = [kept for stored in searches for kept in StoredStrategy.all_of(stored)]
        return tuple(found[:limit])

    async def search(self, owner: str, search_id: UUID) -> StoredSearch:
        for stored in self._searches.get(owner, []):
            if stored.id == search_id:
                return stored
        raise RecordNotFoundError(f"No search {search_id}")

    async def strategy(self, owner: str, search_id: UUID, definition_hash: str) -> StoredStrategy:
        for stored in self._searches.get(owner, []):
            if stored.id == search_id:
                for kept in StoredStrategy.all_of(stored):
                    if kept.kept.definition_hash == definition_hash:
                        return kept
        raise RecordNotFoundError(f"No strategy {definition_hash} in search {search_id}")

    def _family(self, owner: str, symbol: str, frequency: Frequency) -> tuple[StoredSearch, ...]:
        family = family_symbol(symbol)
        return tuple(
            stored
            for stored in self._searches.get(owner, [])
            if stored.search.symbol == family and stored.search.frequency == frequency
        )


class InMemoryWatchStore:
    """The markets each owner watches, with their nights queued on in-memory jobs.

    Attributes:
        jobs: Where each night's search is queued.
        armed: The next night armed for each watch, with its owner: what the queue holds.
    """

    def __init__(self, jobs: InMemoryJobRepository, clock: Callable[[], datetime] = _now) -> None:
        self.jobs = jobs
        self._clock = clock
        self._watches: dict[str, dict[UUID, Watch]] = {}
        self.armed: dict[UUID, tuple[str, datetime]] = {}

    def _owned(self, owner: str, watch_id: UUID) -> Watch:
        watch = self._watches.get(owner, {}).get(watch_id)
        if watch is None:
            raise RecordNotFoundError(f"No watch {watch_id}")
        return watch

    async def _audit(self, owner: str, kind: str, watch: Watch) -> None:
        payload: dict[str, JsonValue] = {
            "id": str(watch.id),
            "symbol": watch.symbol,
            "frequency": watch.frequency.value,
        }
        if kind != "watch.removed":
            payload["parameters"] = dict(watch.parameters)
        await self.jobs.audit.append(WATCH_STREAM, kind, payload, owner_id=owner)

    async def watch(
        self,
        owner: str,
        symbol: str,
        frequency: Frequency,
        parameters: Mapping[str, JsonValue],
        *,
        first_night: datetime,
    ) -> tuple[Watch, bool]:
        check_watch(parameters)
        now = self._clock()
        family = family_symbol(symbol)
        kept = self._watches.setdefault(owner, {})
        current = next(
            (w for w in kept.values() if (w.symbol, w.frequency) == (family, frequency)), None
        )
        if current is None:
            watch = Watch(uuid4(), family, frequency, dict(parameters), now, now, first_night)
        else:
            watch = replace(current, parameters=dict(parameters), updated_at=now)
        kept[watch.id] = watch
        self.armed.setdefault(watch.id, (owner, watch.next_night))
        await self._audit(owner, "watch.created" if current is None else "watch.changed", watch)
        return watch, current is None

    async def get(self, owner: str, watch_id: UUID) -> Watch:
        return self._owned(owner, watch_id)

    async def list(self, owner: str) -> tuple[Watch, ...]:
        kept = self._watches.get(owner, {}).values()
        return tuple(sorted(kept, key=lambda watch: (watch.created_at, watch.id)))

    async def remove(self, owner: str, watch_id: UUID) -> None:
        watch = self._owned(owner, watch_id)
        del self._watches[owner][watch_id]
        await self._audit(owner, "watch.removed", watch)

    async def fire(
        self, owner: str, watch_id: UUID, *, seed: int, next_night: datetime
    ) -> Firing | None:
        watch = self._watches.get(owner, {}).get(watch_id)
        if watch is None:
            self.armed.pop(watch_id, None)
            return None
        parameters = watch.search(seed)
        if watch.last_job is not None and not await self._finished(owner, watch.last_job):
            watch = replace(watch, next_night=next_night, skipped=watch.skipped + 1)
            job = None
        else:
            job = await self.jobs.submit(owner, NIGHT_JOB_KIND, parameters)
            watch = replace(
                watch,
                next_night=next_night,
                last_night=self._clock(),
                last_job=job.id,
                nights=watch.nights + 1,
            )
        self._watches[owner][watch_id] = watch
        self.armed[watch_id] = (owner, next_night)
        return Firing(watch, job)

    async def _finished(self, owner: str, job_id: UUID) -> bool:
        try:
            return (await self.jobs.get(owner, job_id)).status.finished
        except RecordNotFoundError:  # only a finished job can be removed
            return True


def _incubation_key(plan: IncubationPlan) -> tuple[str, str, str]:
    return plan.symbol, plan.frequency.value, plan.strategy.definition_hash


def _instant(bar: pd.Timestamp) -> pd.Timestamp:
    """A bar label as a comparable instant: a session at its midnight in UTC."""
    return bar if bar.tzinfo is not None else bar.tz_localize("UTC")
