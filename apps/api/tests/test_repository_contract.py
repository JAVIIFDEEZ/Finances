"""One contract for every repository: the in-memory reference and the PostgreSQL one.

Each test runs against both. What a use case learns with the in-memory repository therefore
holds on the real database.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import uuid4

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.conformal import PredictionSet
from investinglab.analytics.direction import Call, Verdict
from investinglab.analytics.search import STRATEGIES, SearchDirection, random_spec
from investinglab.domain.errors import DomainError
from investinglab.domain.heartbeat import SourceHeartbeat, SourceStatus
from investinglab.domain.incubation import DecayRule, IncubationPlan, IncubationPolicy
from investinglab.domain.laboratory import KeptStrategy, SearchRecord, Standing
from investinglab.domain.portfolio import RebalancePolicy
from investinglab.domain.portfolio_incubation import PortfolioIncubationPlan, PortfolioMember
from investinglab.domain.predictions import PredictionRecord, Resolution, Status
from investinglab.domain.time import Frequency
from investinglab.ports import (
    JOB_STREAM,
    PAUSED,
    WATCH_STREAM,
    AuditLog,
    DuplicateNameError,
    HeartbeatStore,
    IncubationStore,
    JobError,
    JobRepository,
    JobStateError,
    JobStatus,
    JsonValue,
    OutcomeExistsError,
    PortfolioIncubationStore,
    PortfolioRepository,
    PortfolioSpec,
    PredictionStore,
    RecordNotFoundError,
    SearchFamily,
    SearchRegistry,
    StoredStrategy,
    VersionConflictError,
    WatchStore,
    job_outcome,
)
from investinglab_api.persistence import (
    SqlAuditLog,
    SqlHeartbeatStore,
    SqlIncubationStore,
    SqlJobRepository,
    SqlPortfolioIncubationStore,
    SqlPortfolioRepository,
    SqlPredictionStore,
    SqlSearchRegistry,
    SqlWatchStore,
    queue_app,
)
from support.repositories import (
    PORTFOLIO_STREAM,
    InMemoryAuditLog,
    InMemoryHeartbeatStore,
    InMemoryIncubationStore,
    InMemoryJobRepository,
    InMemoryPortfolioIncubationStore,
    InMemoryPortfolioRepository,
    InMemoryPredictionStore,
    InMemorySearchRegistry,
    InMemoryWatchStore,
)

if TYPE_CHECKING:
    from uuid import UUID

    from investinglab.analytics.search import StrategySpec

type Repositories = tuple[PortfolioRepository, AuditLog]
type JobStores = tuple[JobRepository, AuditLog]
type WatchStores = tuple[WatchStore, JobRepository, AuditLog]


class Clock:
    """A clock that never repeats an instant: listings have a definite order."""

    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        self.now += timedelta(milliseconds=1)
        return self.now


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.integration)])
def repositories(request: pytest.FixtureRequest) -> Repositories:
    clock = Clock()
    if request.param == "memory":
        audit = InMemoryAuditLog(clock)
        return InMemoryPortfolioRepository(audit, clock), audit
    database = request.getfixturevalue("database")
    return SqlPortfolioRepository(database, clock), SqlAuditLog(database, clock)


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.integration)])
def job_stores(request: pytest.FixtureRequest) -> JobStores:
    clock = Clock()
    if request.param == "memory":
        audit = InMemoryAuditLog(clock)
        return InMemoryJobRepository(audit, clock), audit
    database = request.getfixturevalue("database")
    postgres = request.getfixturevalue("postgres")
    return SqlJobRepository(database, queue_app(postgres["app"]), clock), SqlAuditLog(
        database, clock
    )


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.integration)])
def heartbeats(request: pytest.FixtureRequest) -> HeartbeatStore:
    if request.param == "memory":
        return InMemoryHeartbeatStore()
    return SqlHeartbeatStore(request.getfixturevalue("database"))


@pytest.fixture
def owner() -> str:
    """An owner nobody else uses: the tests share one database."""
    return f"owner-{uuid4().hex[:12]}"


def spec(name: str = "Core", **changes: object) -> PortfolioSpec:
    fields: dict[str, object] = {
        "name": name,
        "weights": (("AAA.MC", 0.6), ("BBB.MC", 0.4)),
        **changes,
    }
    return PortfolioSpec(**fields)  # type: ignore[arg-type]


async def test_a_saved_portfolio_reads_back_exactly(repositories: Repositories, owner: str) -> None:
    portfolios, _ = repositories
    full = spec(
        "Global · ñ",
        weights=(("BBB.MC", -0.25), ("AAA.MC", 1.25)),
        base_currency="EUR",
        rebalance=RebalancePolicy.threshold(0.05),
        allow_short=True,
        start=date(2020, 1, 2),
        end=date(2025, 6, 30),
        frequency=Frequency.WEEK_1,
    )

    saved = await portfolios.add(owner, full)
    read = await portfolios.get(owner, saved.id)

    assert read == saved
    assert read.value == full
    assert (read.version, read.owner_id) == (1, owner)
    assert read.created_at == read.updated_at
    assert read.created_at.tzinfo is not None


async def test_every_policy_survives_the_round_trip(repositories: Repositories, owner: str) -> None:
    portfolios, _ = repositories
    policies = [
        RebalancePolicy.buy_and_hold(),
        RebalancePolicy.periodic(Frequency.QUARTER_1),
        RebalancePolicy.threshold(0.1),
    ]

    for number, policy in enumerate(policies):
        saved = await portfolios.add(owner, spec(f"P{number}", rebalance=policy))
        assert (await portfolios.get(owner, saved.id)).value.rebalance == policy


async def test_one_owner_never_sees_anothers_portfolios(
    repositories: Repositories, owner: str
) -> None:
    portfolios, _ = repositories
    other = f"{owner}-other"
    mine = await portfolios.add(owner, spec("Mine"))
    theirs = await portfolios.add(other, spec("Theirs"))

    assert [r.id for r in (await portfolios.list(owner)).items] == [mine.id]
    assert [r.id for r in (await portfolios.list(other)).items] == [theirs.id]
    for attempt in (
        lambda: portfolios.get(owner, theirs.id),
        lambda: portfolios.replace(owner, theirs.id, spec("Stolen"), expected_version=1),
        lambda: portfolios.remove(owner, theirs.id, expected_version=1),
    ):
        with pytest.raises(RecordNotFoundError):  # not found, never "forbidden"
            await attempt()
    assert (await portfolios.get(other, theirs.id)).value.name == "Theirs"


async def test_names_are_unique_per_owner_not_globally(
    repositories: Repositories, owner: str
) -> None:
    portfolios, _ = repositories
    first = await portfolios.add(owner, spec("Core"))
    second = await portfolios.add(owner, spec("Satellite"))
    await portfolios.add(f"{owner}-other", spec("Core"))  # another owner may reuse the name

    with pytest.raises(DuplicateNameError, match="Core"):
        await portfolios.add(owner, spec("Core"))
    with pytest.raises(DuplicateNameError, match="Core"):
        await portfolios.replace(owner, second.id, spec("Core"), expected_version=1)

    kept = await portfolios.replace(owner, first.id, spec("Core"), expected_version=1)
    assert kept.version == 2  # keeping its own name is no conflict
    assert (await portfolios.get(owner, second.id)).version == 1  # the refused change left it


async def test_a_replacement_needs_the_version_it_read(
    repositories: Repositories, owner: str
) -> None:
    portfolios, _ = repositories
    saved = await portfolios.add(owner, spec("Core"))

    changed = await portfolios.replace(
        owner, saved.id, spec("Core v2", allow_short=True), expected_version=1
    )

    assert (changed.version, changed.value.name, changed.value.allow_short) == (2, "Core v2", True)
    assert changed.created_at == saved.created_at
    assert changed.updated_at > saved.updated_at
    with pytest.raises(VersionConflictError) as conflict:  # a second writer with a stale copy
        await portfolios.replace(owner, saved.id, spec("Lost update"), expected_version=1)
    assert conflict.value.current_version == 2
    assert (await portfolios.get(owner, saved.id)).value.name == "Core v2"


async def test_a_removal_needs_the_version_it_read(repositories: Repositories, owner: str) -> None:
    portfolios, _ = repositories
    saved = await portfolios.add(owner, spec("Core"))
    await portfolios.replace(owner, saved.id, spec("Core"), expected_version=1)

    with pytest.raises(VersionConflictError) as conflict:
        await portfolios.remove(owner, saved.id, expected_version=1)
    assert conflict.value.current_version == 2
    await portfolios.remove(owner, saved.id, expected_version=2)

    with pytest.raises(RecordNotFoundError):
        await portfolios.get(owner, saved.id)
    with pytest.raises(RecordNotFoundError):
        await portfolios.remove(owner, saved.id, expected_version=2)
    assert (await portfolios.list(owner)).items == ()


async def test_missing_portfolios_are_not_found(repositories: Repositories, owner: str) -> None:
    portfolios, _ = repositories

    with pytest.raises(RecordNotFoundError):
        await portfolios.get(owner, uuid4())
    with pytest.raises(RecordNotFoundError):
        await portfolios.replace(owner, uuid4(), spec(), expected_version=1)


async def test_listings_page_from_the_most_recently_updated(
    repositories: Repositories, owner: str
) -> None:
    portfolios, _ = repositories
    saved = [await portfolios.add(owner, spec(f"P{number}")) for number in range(5)]
    await portfolios.replace(owner, saved[1].id, spec("P1 touched"), expected_version=1)
    expected = ["P1 touched", "P4", "P3", "P2", "P0"]

    first = await portfolios.list(owner, limit=2)
    second = await portfolios.list(owner, limit=2, cursor=first.next_cursor)
    third = await portfolios.list(owner, limit=2, cursor=second.next_cursor)

    names = [r.value.name for page in (first, second, third) for r in page.items]
    assert names == expected
    assert first.next_cursor is not None
    assert second.next_cursor is not None
    assert third.next_cursor is None
    assert [r.value.name for r in (await portfolios.list(owner)).items] == expected
    with pytest.raises(DomainError, match="cursor"):
        await portfolios.list(owner, cursor="not-a-cursor")


async def test_every_change_leaves_an_entry_in_the_audit_log(
    repositories: Repositories, owner: str
) -> None:
    portfolios, audit = repositories
    start = len(await audit.read(PORTFOLIO_STREAM, limit=100_000))
    saved = await portfolios.add(owner, spec("Core"))
    await portfolios.replace(owner, saved.id, spec("Core v2"), expected_version=1)
    await portfolios.remove(owner, saved.id, expected_version=2)
    await portfolios.add(owner, spec("Dup"))
    with pytest.raises(DuplicateNameError):  # a refused change leaves no entry
        await portfolios.add(owner, spec("Dup"))

    entries = [
        e
        for e in await audit.read(PORTFOLIO_STREAM, after=start, limit=100_000)
        if e.owner_id == owner
    ]

    assert [(e.kind, e.details["name"], e.details["version"]) for e in entries] == [
        ("portfolio.created", "Core", 1),
        ("portfolio.replaced", "Core v2", 2),
        ("portfolio.removed", "Core v2", 2),
        ("portfolio.created", "Dup", 1),
    ]
    assert all(e.details["id"] == str(saved.id) for e in entries[:3])
    assert (await audit.verify(PORTFOLIO_STREAM)).intact


# ── Background jobs ────────────────────────────────────────────────────────

PARAMETERS: dict[str, JsonValue] = {
    "portfolio": {"holdings": [{"symbol": "AAA.MC", "weight": 1.0}]},
    "n_paths": 500,
}


async def test_a_submitted_job_reads_back_queued(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores

    job = await jobs.submit(owner, "simulation", PARAMETERS)
    read = await jobs.get(owner, job.id)

    assert read == job
    assert (read.status, read.kind, read.owner_id, read.attempts) == (
        JobStatus.QUEUED,
        "simulation",
        owner,
        0,
    )
    assert read.parameters == PARAMETERS
    assert (read.started_at, read.finished_at, read.progress, read.result) == (
        None,
        None,
        None,
        None,
    )
    assert read.created_at.tzinfo is not None


@pytest.mark.parametrize(
    ("kind", "parameters", "problem"),
    [
        ("", {}, "kind"),
        ("x" * 41, {}, "kind"),
        ("simulation", {"value": float("nan")}, "plain JSON"),
    ],
    ids=["empty-kind", "long-kind", "nan"],
)
async def test_a_submission_is_validated(
    job_stores: JobStores, owner: str, kind: str, parameters: dict[str, object], problem: str
) -> None:
    jobs, _ = job_stores

    with pytest.raises(DomainError, match=problem):
        await jobs.submit(owner, kind, parameters)  # type: ignore[arg-type]
    assert (await jobs.list(owner)).items == ()


async def test_a_job_runs_from_queued_to_succeeded(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores
    job = await jobs.submit(owner, "simulation", PARAMETERS)

    started = await jobs.start(owner, job.id)
    asked = await jobs.report(owner, job.id, progress=0.25, stage="simulating")
    running = await jobs.get(owner, job.id)
    done = await jobs.succeed(owner, job.id, {"paths": [1.0, 2.5], "label": "ñ"})

    assert started is not None
    assert (started.status, started.attempts) == (JobStatus.RUNNING, 1)
    assert started.started_at is not None
    assert asked is False
    assert (running.progress, running.stage) == (0.25, "simulating")
    assert (done.status, done.progress, done.stage) == (JobStatus.SUCCEEDED, 1.0, None)
    assert done.result == {"paths": [1.0, 2.5], "label": "ñ"}
    assert done.finished_at is not None
    assert await jobs.get(owner, job.id) == done


async def test_a_failed_job_keeps_its_error(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores
    job = await jobs.submit(owner, "simulation", PARAMETERS)
    await jobs.start(owner, job.id)
    error = JobError("data-not-found", "Data not found", "Nobody has NOPE.MC")

    failed = await jobs.fail(owner, job.id, error)

    assert (failed.status, failed.error, failed.result) == (JobStatus.FAILED, error, None)
    assert (await jobs.get(owner, job.id)).error == error


async def test_cancelling_a_queued_job_finishes_it(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores
    job = await jobs.submit(owner, "simulation", PARAMETERS)

    cancelled = await jobs.cancel(owner, job.id)

    assert cancelled.status is JobStatus.CANCELLED
    assert cancelled.finished_at is not None
    assert await jobs.start(owner, job.id) is None  # the worker that takes it skips it
    with pytest.raises(JobStateError) as refused:
        await jobs.cancel(owner, job.id)
    assert refused.value.status is JobStatus.CANCELLED


async def test_cancelling_a_running_job_asks_it_to_stop(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores
    job = await jobs.submit(owner, "simulation", PARAMETERS)
    await jobs.start(owner, job.id)

    asked = await jobs.cancel(owner, job.id)
    told = await jobs.report(owner, job.id, progress=0.5, stage=None)
    stopped = await jobs.stopped(owner, job.id)

    assert (asked.status, asked.cancel_requested) == (JobStatus.RUNNING, True)
    assert told is True
    assert (stopped.status, stopped.result, stopped.error, stopped.stage) == (
        JobStatus.CANCELLED,
        None,
        None,
        None,
    )


async def test_only_a_running_job_can_finish(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores
    job = await jobs.submit(owner, "simulation", PARAMETERS)

    with pytest.raises(JobStateError) as queued:
        await jobs.succeed(owner, job.id, {"early": True})
    await jobs.start(owner, job.id)
    await jobs.succeed(owner, job.id, {"done": True})
    with pytest.raises(JobStateError) as twice:
        await jobs.fail(owner, job.id, JobError("internal-error", "Internal error", "late"))

    assert queued.value.status is JobStatus.QUEUED
    assert twice.value.status is JobStatus.SUCCEEDED
    assert await jobs.report(owner, job.id, progress=0.1, stage=None) is False
    assert await jobs.start(owner, job.id) is None  # a finished job never runs again


async def test_a_lost_worker_lets_the_job_start_again(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores
    job = await jobs.submit(owner, "simulation", PARAMETERS)

    await jobs.start(owner, job.id)
    again = await jobs.start(owner, job.id)

    assert again is not None
    assert (again.status, again.attempts) == (JobStatus.RUNNING, 2)


async def test_a_released_job_waits_again_without_spending_an_attempt(
    job_stores: JobStores, owner: str
) -> None:
    jobs, audit = job_stores
    job = await jobs.submit(owner, "simulation", PARAMETERS)
    await jobs.start(owner, job.id)
    await jobs.report(owner, job.id, progress=0.4, stage="simulating")

    released = await jobs.release(owner, job.id)
    again = await jobs.start(owner, job.id)

    assert released is not None
    assert (released.status, released.stage, released.progress) == (JobStatus.QUEUED, PAUSED, None)
    assert (released.attempts, released.started_at) == (0, None)
    assert again is not None
    assert (again.status, again.attempts) == (JobStatus.RUNNING, 1)
    kinds = [entry.kind for entry in await audit.read(JOB_STREAM, limit=100_000)]
    assert "job.released" in kinds
    assert (await audit.verify(JOB_STREAM)).intact


async def test_only_a_running_job_is_released(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores
    queued = await jobs.submit(owner, "simulation", PARAMETERS)
    done = await jobs.submit(owner, "simulation", PARAMETERS)
    await jobs.start(owner, done.id)
    await jobs.succeed(owner, done.id, {"ok": True})

    assert await jobs.release(owner, queued.id) is None
    assert await jobs.release(owner, done.id) is None
    assert await jobs.release("someone-else", queued.id) is None
    assert (await jobs.get(owner, done.id)).status is JobStatus.SUCCEEDED


async def test_a_released_job_its_owner_cancelled_ends_cancelled(
    job_stores: JobStores, owner: str
) -> None:
    jobs, _ = job_stores
    job = await jobs.submit(owner, "simulation", PARAMETERS)
    await jobs.start(owner, job.id)
    await jobs.cancel(owner, job.id)

    released = await jobs.release(owner, job.id)

    assert released is not None
    assert (released.status, released.stage) == (JobStatus.CANCELLED, None)


async def test_only_a_finished_job_can_be_removed(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores
    job = await jobs.submit(owner, "simulation", PARAMETERS)

    with pytest.raises(JobStateError):
        await jobs.remove(owner, job.id)
    await jobs.cancel(owner, job.id)
    await jobs.remove(owner, job.id)

    with pytest.raises(RecordNotFoundError):
        await jobs.get(owner, job.id)


async def test_another_owners_job_does_not_exist(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores
    job = await jobs.submit(owner, "simulation", PARAMETERS)
    stranger = f"{owner}-other"

    for attempt in (
        jobs.get(stranger, job.id),
        jobs.cancel(stranger, job.id),
        jobs.remove(stranger, job.id),
        jobs.succeed(stranger, job.id, {"stolen": True}),
    ):
        with pytest.raises(RecordNotFoundError):
            await attempt
    assert await jobs.start(stranger, job.id) is None
    assert (await jobs.list(stranger)).items == ()
    assert (await jobs.get(owner, job.id)).status is JobStatus.QUEUED


async def test_jobs_are_listed_from_the_newest(job_stores: JobStores, owner: str) -> None:
    jobs, _ = job_stores
    submitted = [await jobs.submit(owner, "simulation", PARAMETERS) for _ in range(5)]

    first = await jobs.list(owner, limit=2)
    second = await jobs.list(owner, limit=2, cursor=first.next_cursor)
    third = await jobs.list(owner, limit=2, cursor=second.next_cursor)

    listed = [job.id for page in (first, second, third) for job in page.items]
    assert listed == [job.id for job in reversed(submitted)]
    assert third.next_cursor is None
    with pytest.raises(DomainError, match="cursor"):
        await jobs.list(owner, cursor="not-a-cursor")


async def test_every_outcome_leaves_an_entry_in_the_audit_log(
    job_stores: JobStores, owner: str
) -> None:
    jobs, audit = job_stores
    start = len(await audit.read(JOB_STREAM, limit=100_000))
    done = await jobs.submit(owner, "simulation", PARAMETERS)
    await jobs.start(owner, done.id)
    succeeded = await jobs.succeed(owner, done.id, {"value": 1.5})
    dropped = await jobs.submit(owner, "simulation", PARAMETERS)
    await jobs.cancel(owner, dropped.id)
    await jobs.remove(owner, dropped.id)

    entries = [
        e for e in await audit.read(JOB_STREAM, after=start, limit=100_000) if e.owner_id == owner
    ]

    assert [e.kind for e in entries] == [
        "job.submitted",
        "job.succeeded",
        "job.submitted",
        "job.cancelled",
        "job.removed",
    ]
    assert entries[1].details == job_outcome(succeeded)  # the result's digest, not the result
    assert "result_sha256" in entries[1].details
    assert (await audit.verify(JOB_STREAM)).intact


# ── Source heartbeats (ADR-0047) ─────────────────────────────────────


@pytest.fixture
def source() -> str:
    """A source nobody else checks: the table is global and the tests share one database."""
    return f"source-{uuid4().hex[:12]}"


def _check(
    source: str, at: datetime, *, ok: bool = True, latency: float = 0.4321
) -> SourceHeartbeat:
    if ok:
        latest = datetime(2026, 11, 20, tzinfo=UTC)
        return SourceHeartbeat(source, at, ok=True, latency=latency, latest=latest)
    error = "TimeoutError: " + "x" * 290  # about as long as one is kept
    return SourceHeartbeat(source, at, ok=False, latency=latency, error=error)


async def _status_of(store: HeartbeatStore, source: str) -> list[SourceStatus]:
    return [status for status in await store.statuses() if status.provider == source]


async def test_a_heartbeat_reads_back_exactly(heartbeats: HeartbeatStore, source: str) -> None:
    checked = datetime(2026, 11, 23, 9, 15, 30, 123456, tzinfo=UTC)

    recorded = await heartbeats.record(_check(source, checked))

    assert recorded == SourceStatus(_check(source, checked), checked, 0)
    assert await _status_of(heartbeats, source) == [recorded]


async def test_failures_add_up_until_the_source_answers(
    heartbeats: HeartbeatStore, source: str
) -> None:
    start = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)
    at = [start + timedelta(minutes=15 * step) for step in range(4)]

    await heartbeats.record(_check(source, at[0]))
    await heartbeats.record(_check(source, at[1], ok=False))
    failing = await heartbeats.record(_check(source, at[2], ok=False, latency=30.0))

    assert (failing.last_ok_at, failing.failures) == (at[0], 2)
    assert failing.heartbeat == _check(source, at[2], ok=False, latency=30.0)
    assert await _status_of(heartbeats, source) == [failing]
    back = await heartbeats.record(_check(source, at[3]))
    assert (back.last_ok_at, back.failures, back.heartbeat.error) == (at[3], 0, None)


async def test_a_source_that_never_answered(heartbeats: HeartbeatStore, source: str) -> None:
    status = await heartbeats.record(_check(source, datetime.now(UTC), ok=False))

    assert (status.last_ok_at, status.failures, status.heartbeat.latest) == (None, 1, None)


async def test_sources_are_listed_by_name(heartbeats: HeartbeatStore, source: str) -> None:
    now = datetime.now(UTC)
    for name in (f"{source}-b", f"{source}-a", f"{source}-c"):
        await heartbeats.record(_check(name, now))

    names = [status.provider for status in await heartbeats.statuses()]

    mine = [name for name in names if name.startswith(source)]
    assert mine == [f"{source}-a", f"{source}-b", f"{source}-c"]
    assert names == sorted(names)


# ── Prediction record (ADR-0071) ─────────────────────────────────────

HOURS = pd.date_range("2026-10-01", periods=48, freq="h", tz="UTC")
MADE = datetime(2026, 11, 1, 9, 30, 15, 123456, tzinfo=UTC)


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.integration)])
def predictions(request: pytest.FixtureRequest) -> PredictionStore:
    if request.param == "memory":
        return InMemoryPredictionStore(Clock())
    return SqlPredictionStore(request.getfixturevalue("database"), Clock())


def _call(position: int = 10, **changes: object) -> PredictionRecord:
    fields: dict[str, object] = {
        "symbol": "BTCUSDT",
        "frequency": Frequency.HOUR_1,
        "horizon": 5,
        "bar": HOURS[position],
        "close": 61234.56789,
        "call": Call.UP,
        "probability": 0.6123456789,
        "verdict": Verdict.WEAK,
        "promised": 0.5432109876,
        "made_at": MADE,
        "continuous": True,
        "prediction_set": PredictionSet(up=True, down=False),
        "alpha": 0.1,
        **changes,
    }
    return PredictionRecord(**fields)  # type: ignore[arg-type]


def _session_call() -> PredictionRecord:
    """A daily call on a market that closes: its bar is a session, without a time zone."""
    return _call(
        frequency=Frequency.DAY_1,
        bar=pd.Timestamp("2026-10-15"),
        continuous=False,
        call=Call.NEUTRAL,
        prediction_set=None,
        alpha=None,
        symbol="SAN.MC",
    )


@pytest.mark.parametrize("call", [_call(), _session_call()], ids=["hourly", "session"])
async def test_a_call_reads_back_exactly(
    predictions: PredictionStore, owner: str, call: PredictionRecord
) -> None:
    stored, created = await predictions.record(owner, call)

    assert created
    assert stored.record == call
    assert stored.record.bar.tzinfo == call.bar.tzinfo
    assert await predictions.pending(owner) == (stored,)
    assert await predictions.history(owner) == ((stored, Resolution(Status.PENDING)),)


async def test_calling_the_same_bar_again_is_the_first_call(
    predictions: PredictionStore, owner: str
) -> None:
    first, _ = await predictions.record(owner, _call())

    again, created = await predictions.record(owner, _call(probability=0.9, call=Call.UP))

    assert not created
    assert again == first
    assert len(await predictions.history(owner)) == 1
    other, created = await predictions.record(owner, _call(horizon=1))
    assert created
    assert other.id != first.id


async def test_one_owner_never_sees_anothers_calls(
    predictions: PredictionStore, owner: str
) -> None:
    stored, _ = await predictions.record(owner, _call())
    stranger = f"{owner}-other"

    assert await predictions.pending(stranger) == ()
    assert await predictions.history(stranger) == ()
    with pytest.raises(RecordNotFoundError):
        await predictions.settle(stranger, stored.id, Resolution(Status.LOST))
    mine, created = await predictions.record(stranger, _call())
    assert created
    assert mine.id != stored.id


@pytest.mark.parametrize(
    "outcome",
    [
        Resolution(Status.RESOLVED, HOURS[15], 61234.56789, 61300.125, revised=True),
        Resolution(Status.GAP, HOURS[15]),
        Resolution(Status.LOST),
    ],
    ids=["resolved", "gap", "lost"],
)
async def test_an_outcome_is_kept_once_and_is_final(
    predictions: PredictionStore, owner: str, outcome: Resolution
) -> None:
    stored, _ = await predictions.record(owner, _call())

    await predictions.settle(owner, stored.id, outcome)

    assert await predictions.history(owner) == ((stored, outcome),)
    assert await predictions.pending(owner) == ()
    with pytest.raises(OutcomeExistsError):
        await predictions.settle(owner, stored.id, Resolution(Status.LOST))
    assert await predictions.history(owner) == ((stored, outcome),)


async def test_a_session_outcome_reads_back_as_a_session(
    predictions: PredictionStore, owner: str
) -> None:
    stored, _ = await predictions.record(owner, _session_call())
    outcome = Resolution(Status.RESOLVED, pd.Timestamp("2026-10-22"), 3.5, 3.25)

    await predictions.settle(owner, stored.id, outcome)

    [(_, found)] = await predictions.history(owner)
    assert found == outcome
    assert found.target is not None
    assert found.target.tzinfo is None


async def test_a_pending_resolution_is_not_an_outcome(
    predictions: PredictionStore, owner: str
) -> None:
    stored, _ = await predictions.record(owner, _call())

    with pytest.raises(ValueError, match="pending"):
        await predictions.settle(owner, stored.id, Resolution(Status.PENDING))
    with pytest.raises(RecordNotFoundError):
        await predictions.settle(owner, uuid4(), Resolution(Status.LOST))


async def test_pending_calls_come_from_the_oldest_bar(
    predictions: PredictionStore, owner: str
) -> None:
    late, _ = await predictions.record(owner, _call(30))
    early, _ = await predictions.record(owner, _call(5))
    middle, _ = await predictions.record(owner, _call(20))
    await predictions.settle(owner, middle.id, Resolution(Status.LOST))

    assert await predictions.pending(owner) == (early, late)
    assert await predictions.pending(owner, limit=1) == (early,)


async def test_the_history_comes_in_the_order_the_calls_were_made(
    predictions: PredictionStore, owner: str
) -> None:
    second, _ = await predictions.record(owner, _call(5, made_at=MADE + timedelta(hours=1)))
    first, _ = await predictions.record(owner, _call(6, made_at=MADE))
    other, _ = await predictions.record(owner, _call(7, symbol="ETHUSDT"))

    assert [stored for stored, _ in await predictions.history(owner)] == [first, other, second]
    assert [stored for stored, _ in await predictions.history(owner, symbol="ETHUSDT")] == [other]


# ── Incubations (ADR-0075) ───────────────────────────────────────────


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.integration)])
def incubations(request: pytest.FixtureRequest) -> IncubationStore:
    if request.param == "memory":
        return InMemoryIncubationStore(Clock())
    return SqlIncubationStore(request.getfixturevalue("database"), Clock())


def _plan(**changes: object) -> IncubationPlan:
    fields: dict[str, object] = {
        "symbol": "BTC/USDT",
        "strategy": STRATEGIES["ema_trend"].spec,
        **changes,
    }
    return IncubationPlan(**fields)  # type: ignore[arg-type]


def _full_plan() -> IncubationPlan:
    """Every field away from its default, a drawn strategy and a stricter policy."""
    return _plan(
        symbol="SAN.MC",
        strategy=random_spec(np.random.default_rng(7), SearchDirection.AUTO),
        frequency=Frequency.HOUR_4,
        profile="XMAD",
        taxable=True,
        commission_bps=7.123456789,
        minimum_commission=1.5,
        slippage_bps=3.25,
        initial_capital=25_000.125,
        policy=IncubationPolicy(
            min_days=30.5,
            min_trades=12,
            require_profitable=True,
            min_psr=0.975,
            benchmark_sharpe=0.5,
            decay=DecayRule(min_trades=2, max_drawdown=0.125, max_loss=0.05),
        ),
    )


@pytest.mark.parametrize("plan", [_plan(), _full_plan()], ids=["defaults", "full"])
async def test_an_incubation_reads_back_exactly(
    incubations: IncubationStore, owner: str, plan: IncubationPlan
) -> None:
    stored, created = await incubations.fix(owner, plan)

    assert created
    assert stored.plan == plan
    assert stored.plan.strategy.definition_hash == plan.strategy.definition_hash
    assert stored.fixed_at.tzinfo is not None
    assert await incubations.get(owner, stored.id) == stored
    assert await incubations.list(owner) == (stored,)


async def test_fixing_the_same_strategy_again_is_the_first_incubation(
    incubations: IncubationStore, owner: str
) -> None:
    first, _ = await incubations.fix(owner, _plan())

    again, created = await incubations.fix(
        owner, _plan(commission_bps=50.0, policy=IncubationPolicy(min_days=60))
    )

    assert not created
    assert again == first
    others = [
        _plan(frequency=Frequency.HOUR_1),
        _plan(symbol="ETH/USDT"),
        _plan(strategy=STRATEGIES["rsi_reversal"].spec),
    ]
    for plan in others:
        other, created = await incubations.fix(owner, plan)
        assert created
        assert other.id != first.id
    assert len(await incubations.list(owner)) == 1 + len(others)


async def test_one_owner_never_sees_anothers_incubations(
    incubations: IncubationStore, owner: str
) -> None:
    stored, _ = await incubations.fix(owner, _plan())
    stranger = f"{owner}-other"

    assert await incubations.list(stranger) == ()
    with pytest.raises(RecordNotFoundError):
        await incubations.get(stranger, stored.id)
    mine, created = await incubations.fix(stranger, _plan())
    assert created
    assert mine.id != stored.id
    assert mine.fixed_at > stored.fixed_at


async def test_missing_incubations_are_not_found(incubations: IncubationStore, owner: str) -> None:
    with pytest.raises(RecordNotFoundError):
        await incubations.get(owner, uuid4())


async def test_incubations_are_listed_from_the_most_recently_fixed(
    incubations: IncubationStore, owner: str
) -> None:
    first, _ = await incubations.fix(owner, _plan())
    second, _ = await incubations.fix(owner, _plan(symbol="ETH/USDT"))
    third, _ = await incubations.fix(owner, _plan(symbol="SOL/USDT"))
    await incubations.fix(owner, _plan())  # the first again changes nothing

    assert await incubations.list(owner) == (third, second, first)


# ── Portfolio incubations (ADR-0090) ────────────────────────────────


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.integration)])
def portfolio_incubations(request: pytest.FixtureRequest) -> PortfolioIncubationStore:
    if request.param == "memory":
        return InMemoryPortfolioIncubationStore(Clock())
    return SqlPortfolioIncubationStore(request.getfixturevalue("database"), Clock())


def _portfolio(*weights: float, **changes: object) -> PortfolioIncubationPlan:
    symbols = ("BTC/USDT", "SAN.MC", "ETH/USDT")
    shares = weights or (0.5, 0.5)
    members = tuple(
        PortfolioMember(symbol, STRATEGIES["ema_trend"].spec, weight)
        for symbol, weight in zip(symbols, shares, strict=False)
    )
    return PortfolioIncubationPlan(members=members, **changes)  # type: ignore[arg-type]


def _full_portfolio() -> PortfolioIncubationPlan:
    """Every field away from its default, a drawn strategy and a stricter policy."""
    return PortfolioIncubationPlan(
        members=(
            PortfolioMember(
                "SAN.MC",
                random_spec(np.random.default_rng(7), SearchDirection.AUTO),
                0.123456789,
                frequency=Frequency.HOUR_4,
                profile="XMAD",
                taxable=True,
                commission_bps=7.123456789,
                minimum_commission=1.5,
                slippage_bps=3.25,
            ),
            PortfolioMember("BTC/USDT", STRATEGIES["rsi_reversal"].spec, 0.876543211),
        ),
        initial_capital=25_000.125,
        policy=IncubationPolicy(
            min_days=30.5,
            min_trades=12,
            require_profitable=True,
            min_psr=0.975,
            benchmark_sharpe=0.5,
            decay=DecayRule(min_trades=2, max_drawdown=0.125, max_loss=0.05),
        ),
    )


@pytest.mark.parametrize("plan", [_portfolio(), _full_portfolio()], ids=["defaults", "full"])
async def test_a_portfolio_incubation_reads_back_exactly(
    portfolio_incubations: PortfolioIncubationStore, owner: str, plan: PortfolioIncubationPlan
) -> None:
    stored, created = await portfolio_incubations.fix(owner, plan)

    assert created
    assert stored.plan == plan
    assert stored.plan.definition_hash == plan.definition_hash
    assert stored.fixed_at.tzinfo is not None
    assert await portfolio_incubations.get(owner, stored.id) == stored
    assert await portfolio_incubations.list(owner) == (stored,)


async def test_fixing_the_same_portfolio_again_is_the_first_incubation(
    portfolio_incubations: PortfolioIncubationStore, owner: str
) -> None:
    first, _ = await portfolio_incubations.fix(owner, _portfolio())

    reordered = PortfolioIncubationPlan(
        members=tuple(reversed(_portfolio().members)),
        initial_capital=50_000.0,
        policy=IncubationPolicy(min_days=60),
    )
    again, created = await portfolio_incubations.fix(owner, reordered)

    assert not created
    assert again == first  # its clock does not restart
    others = [_portfolio(0.6, 0.4), _portfolio(0.25, 0.25, 0.5)]
    for plan in others:
        other, created = await portfolio_incubations.fix(owner, plan)
        assert created
        assert other.id != first.id
    assert len(await portfolio_incubations.list(owner)) == 1 + len(others)


async def test_one_owner_never_sees_anothers_portfolio_incubations(
    portfolio_incubations: PortfolioIncubationStore, owner: str
) -> None:
    stored, _ = await portfolio_incubations.fix(owner, _portfolio())
    stranger = f"{owner}-other"

    assert await portfolio_incubations.list(stranger) == ()
    with pytest.raises(RecordNotFoundError):
        await portfolio_incubations.get(stranger, stored.id)
    mine, created = await portfolio_incubations.fix(stranger, _portfolio())
    assert created
    assert mine.id != stored.id
    assert mine.fixed_at > stored.fixed_at


async def test_missing_portfolio_incubations_are_not_found(
    portfolio_incubations: PortfolioIncubationStore, owner: str
) -> None:
    with pytest.raises(RecordNotFoundError):
        await portfolio_incubations.get(owner, uuid4())


async def test_portfolio_incubations_are_listed_from_the_most_recently_fixed(
    portfolio_incubations: PortfolioIncubationStore, owner: str
) -> None:
    first, _ = await portfolio_incubations.fix(owner, _portfolio())
    second, _ = await portfolio_incubations.fix(owner, _portfolio(0.6, 0.4))
    third, _ = await portfolio_incubations.fix(owner, _portfolio(0.7, 0.3))
    await portfolio_incubations.fix(owner, _portfolio())  # the first again changes nothing

    assert await portfolio_incubations.list(owner) == (third, second, first)


# ── The Laboratory's searches (ADR-0076) ─────────────────────────────


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.integration)])
def searches(request: pytest.FixtureRequest) -> SearchRegistry:
    if request.param == "memory":
        return InMemorySearchRegistry(Clock())
    return SqlSearchRegistry(request.getfixturevalue("database"), Clock())


def _search(**changes: object) -> SearchRecord:
    fields: dict[str, object] = {
        "symbol": "BTC/USDT",
        "frequency": Frequency.DAY_1,
        "start": pd.Timestamp("2020-01-01"),
        "end": pd.Timestamp("2024-12-31"),
        "holdout_start": pd.Timestamp("2024-01-01"),
        "preset": "fast",
        "seed": 42,
        "direction": SearchDirection.LONG,
        "tried": 180,
        "prior_tried": 0,
        "refused": 3,
        "gated": 4,
        **changes,
    }
    return SearchRecord(**fields)  # type: ignore[arg-type]


def _hourly_search() -> SearchRecord:
    """An intraday search: its bars come back in UTC, with every field away from the default."""
    return _search(
        symbol="ETH/USDT",
        frequency=Frequency.HOUR_1,
        start=pd.Timestamp("2024-01-01 00:00", tz="UTC"),
        end=pd.Timestamp("2024-06-30 23:00", tz="UTC"),
        holdout_start=pd.Timestamp("2024-05-26 13:00", tz="UTC"),
        preset="thorough",
        seed=2**62,
        direction=SearchDirection.BOTH,
        tried=4_321,
        prior_tried=9_000_000_000,
        refused=0,
        gated=12,
        finalists=tuple(
            STRATEGIES[name].spec.definition_hash for name in ("ema_trend", "rsi_reversal")
        ),
    )


@pytest.mark.parametrize("search", [_search(), _hourly_search()], ids=["daily", "hourly"])
async def test_a_search_reads_back_exactly(
    searches: SearchRegistry, owner: str, search: SearchRecord
) -> None:
    stored = await searches.record(owner, search)

    assert stored.search == search
    assert stored.recorded_at.tzinfo is not None
    assert await searches.list(owner) == (stored,)


async def test_a_familys_trials_add_up_whatever_the_preset_seed_or_side(
    searches: SearchRegistry, owner: str
) -> None:
    assert await searches.tried(owner, "BTC/USDT", Frequency.DAY_1) == 0

    await searches.record(owner, _search())
    await searches.record(
        owner, _search(preset="thorough", seed=7, direction=SearchDirection.SHORT, tried=2_000)
    )
    await searches.record(owner, _search(symbol="ETH/USDT", tried=50))
    await searches.record(owner, _search(frequency=Frequency.HOUR_4, tried=70))

    assert await searches.tried(owner, "BTC/USDT", Frequency.DAY_1) == 2_180
    assert await searches.tried(owner, " btc/usdt ", Frequency.DAY_1) == 2_180
    assert await searches.tried(owner, "ETH/USDT", Frequency.DAY_1) == 50
    assert await searches.tried(owner, "BTC/USDT", Frequency.HOUR_4) == 70
    assert await searches.tried(owner, "BTC-USD", Frequency.DAY_1) == 0


async def test_one_owner_never_counts_anothers_searches(
    searches: SearchRegistry, owner: str
) -> None:
    await searches.record(owner, _search())
    stranger = f"{owner}-other"

    assert await searches.tried(stranger, "BTC/USDT", Frequency.DAY_1) == 0
    assert await searches.list(stranger) == ()
    assert await searches.families(stranger) == ()


async def test_families_come_from_the_most_recently_searched(
    searches: SearchRegistry, owner: str
) -> None:
    await searches.record(owner, _search())
    eth = await searches.record(owner, _search(symbol="ETH/USDT", tried=50))
    last = await searches.record(owner, _search(tried=20))

    families = await searches.families(owner)

    assert families == (
        SearchFamily("BTC/USDT", Frequency.DAY_1, searches=2, tried=200, last=last.recorded_at),
        SearchFamily("ETH/USDT", Frequency.DAY_1, searches=1, tried=50, last=eth.recorded_at),
    )


async def test_searches_are_listed_from_the_newest_and_by_market(
    searches: SearchRegistry, owner: str
) -> None:
    first = await searches.record(owner, _search())
    eth = await searches.record(owner, _search(symbol="ETH/USDT"))
    hourly = await searches.record(owner, _search(frequency=Frequency.HOUR_1))
    third = await searches.record(owner, _search(seed=3))

    assert await searches.list(owner) == (third, hourly, eth, first)
    assert await searches.list(owner, limit=2) == (third, hourly)
    assert await searches.list(owner, symbol="btc/usdt") == (third, hourly, first)
    assert await searches.list(owner, symbol="BTC/USDT", frequency=Frequency.DAY_1) == (
        third,
        first,
    )
    assert await searches.list(owner, frequency=Frequency.DAY_1) == (third, eth, first)


def _kept(spec: StrategySpec, *, sharpe: float | None = 1.25, trades: int = 9) -> KeptStrategy:
    earned = sharpe is not None and sharpe > 0
    return KeptStrategy(
        strategy=spec,
        standing=Standing.VALIDATED if earned else Standing.CANDIDATE,
        fitness=0.4125,
        score=71,
        holdout_sharpe=sharpe,
        holdout_return=0.0831 if earned else -0.02,
        holdout_trades=trades,
    )


def _with_strategies(*kept: KeptStrategy, **changes: object) -> SearchRecord:
    return _search(
        finalists=tuple(k.definition_hash for k in kept), strategies=tuple(kept), **changes
    )


def _found(seed: int) -> tuple[KeptStrategy, ...]:
    """Three SYNTHETIC finalists, one of them drawn with every part of the grammar."""
    drawn = random_spec(np.random.default_rng(seed), SearchDirection.AUTO)
    return (
        _kept(STRATEGIES["ema_trend"].spec),
        _kept(drawn, sharpe=-0.4, trades=3),
        _kept(STRATEGIES["rsi_reversal"].spec, sharpe=None, trades=0),
    )


@pytest.mark.parametrize("seed", [1, 2, 3, 5, 8])
async def test_a_searchs_strategies_read_back_exactly(
    searches: SearchRegistry, owner: str, seed: int
) -> None:
    search = _with_strategies(*_found(seed))

    stored = await searches.record(owner, search)

    assert stored.search == search
    assert await searches.list(owner) == (stored,)
    listed = await searches.strategies(owner)
    assert [(s.rank, s.kept) for s in listed] == list(enumerate(search.strategies))
    assert all(s.search_id == stored.id and s.recorded_at == stored.recorded_at for s in listed)
    assert (listed[0].symbol, listed[0].frequency) == ("BTC/USDT", Frequency.DAY_1)
    assert (listed[0].holdout_start, listed[0].end) == (search.holdout_start, search.end)


async def test_strategies_come_from_the_newest_search_and_each_from_its_best(
    searches: SearchRegistry, owner: str
) -> None:
    ema, drawn, rsi = _found(11)
    first = await searches.record(owner, _with_strategies(ema, drawn))
    await searches.record(owner, _search(seed=9))  # a search that kept nothing
    eth = await searches.record(owner, _with_strategies(rsi, symbol="ETH/USDT"))
    hourly = await searches.record(owner, _with_strategies(drawn, ema, frequency=Frequency.HOUR_4))

    def keys(found: tuple[StoredStrategy, ...]) -> list[tuple[UUID, int]]:
        return [(s.search_id, s.rank) for s in found]

    assert keys(await searches.strategies(owner)) == [
        (hourly.id, 0),
        (hourly.id, 1),
        (eth.id, 0),
        (first.id, 0),
        (first.id, 1),
    ]
    assert keys(await searches.strategies(owner, limit=3)) == [
        (hourly.id, 0),
        (hourly.id, 1),
        (eth.id, 0),
    ]
    assert keys(await searches.strategies(owner, symbol=" btc/usdt")) == [
        (hourly.id, 0),
        (hourly.id, 1),
        (first.id, 0),
        (first.id, 1),
    ]
    assert keys(await searches.strategies(owner, frequency=Frequency.DAY_1)) == [
        (eth.id, 0),
        (first.id, 0),
        (first.id, 1),
    ]


async def test_one_strategy_is_found_by_its_search_and_its_hash(
    searches: SearchRegistry, owner: str
) -> None:
    ema, drawn, rsi = _found(13)
    stored = await searches.record(owner, _with_strategies(ema, drawn))
    other = await searches.record(owner, _with_strategies(rsi))

    found = await searches.strategy(owner, stored.id, drawn.definition_hash)

    assert (found.search_id, found.rank, found.kept) == (stored.id, 1, drawn)
    with pytest.raises(RecordNotFoundError):
        await searches.strategy(owner, other.id, drawn.definition_hash)
    with pytest.raises(RecordNotFoundError):
        await searches.strategy(owner, uuid4(), ema.definition_hash)
    with pytest.raises(RecordNotFoundError):
        await searches.strategy(f"{owner}-other", stored.id, ema.definition_hash)
    assert await searches.strategies(f"{owner}-other") == ()


async def test_one_search_is_found_with_what_it_kept(searches: SearchRegistry, owner: str) -> None:
    ema, drawn, rsi = _found(17)
    stored = await searches.record(owner, _with_strategies(ema, drawn))
    await searches.record(owner, _with_strategies(rsi))

    found = await searches.search(owner, stored.id)

    assert found == stored
    assert found.search.strategies == (ema, drawn)
    with pytest.raises(RecordNotFoundError):
        await searches.search(owner, uuid4())
    with pytest.raises(RecordNotFoundError):
        await searches.search(f"{owner}-other", stored.id)


# ── Watched markets (ADR-0077) ───────────────────────────────────────


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.integration)])
def watch_stores(request: pytest.FixtureRequest) -> WatchStores:
    clock = Clock()
    if request.param == "memory":
        audit = InMemoryAuditLog(clock)
        jobs = InMemoryJobRepository(audit, clock)
        return InMemoryWatchStore(jobs, clock), jobs, audit
    database = request.getfixturevalue("database")
    queue = queue_app(request.getfixturevalue("postgres")["app"])
    return (
        SqlWatchStore(database, queue, clock),
        SqlJobRepository(database, queue, clock),
        SqlAuditLog(database, clock),
    )


NIGHT = datetime(2030, 1, 2, 1, 0, tzinfo=UTC)
SEARCH: dict[str, JsonValue] = {"preset": "fast", "direction": "short", "commission_bps": 5.0}


async def test_a_watch_reads_back_exactly(watch_stores: WatchStores, owner: str) -> None:
    watches, _, _ = watch_stores

    watch, created = await watches.watch(
        owner, " itx.mc", Frequency.DAY_1, SEARCH, first_night=NIGHT
    )

    assert created
    assert await watches.get(owner, watch.id) == watch
    assert await watches.list(owner) == (watch,)
    assert (watch.symbol, watch.frequency, dict(watch.parameters)) == (
        "ITX.MC",
        Frequency.DAY_1,
        SEARCH,
    )
    assert (watch.next_night, watch.last_night, watch.last_job) == (NIGHT, None, None)
    assert (watch.nights, watch.skipped) == (0, 0)
    assert watch.created_at == watch.updated_at
    assert watch.created_at.tzinfo is not None


async def test_watching_a_market_again_replaces_its_search_and_keeps_its_night(
    watch_stores: WatchStores, owner: str
) -> None:
    watches, _, _ = watch_stores
    first, _ = await watches.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=NIGHT)

    again, created = await watches.watch(
        owner, "itx.mc", Frequency.DAY_1, {"preset": "thorough"}, first_night=NIGHT + timedelta(1)
    )

    assert not created
    assert (again.id, again.created_at, again.next_night) == (first.id, first.created_at, NIGHT)
    assert dict(again.parameters) == {"preset": "thorough"}
    assert again.updated_at > first.updated_at
    assert await watches.list(owner) == (again,)


async def test_each_frequency_of_a_market_is_a_watch_of_its_own(
    watch_stores: WatchStores, owner: str
) -> None:
    watches, _, _ = watch_stores

    daily, _ = await watches.watch(owner, "BTC/USDT", Frequency.DAY_1, SEARCH, first_night=NIGHT)
    hourly, _ = await watches.watch(owner, "BTC/USDT", Frequency.HOUR_4, SEARCH, first_night=NIGHT)
    eth, _ = await watches.watch(owner, "ETH/USDT", Frequency.DAY_1, SEARCH, first_night=NIGHT)

    assert await watches.list(owner) == (daily, hourly, eth)  # the first watched first


@pytest.mark.parametrize(
    "parameters",
    [{"seed": 3}, {"symbol": "ETH/USDT"}, {"start": "2020-01-01"}, {"preset": float("nan")}],
    ids=["seed", "symbol", "start", "nan"],
)
async def test_a_watch_keeps_nothing_its_nights_set(
    watch_stores: WatchStores, owner: str, parameters: dict[str, JsonValue]
) -> None:
    watches, _, _ = watch_stores

    with pytest.raises(DomainError):
        await watches.watch(owner, "ITX.MC", Frequency.DAY_1, parameters, first_night=NIGHT)
    assert await watches.list(owner) == ()


async def test_a_night_queues_its_search_and_arms_the_next(
    watch_stores: WatchStores, owner: str
) -> None:
    watches, jobs, _ = watch_stores
    watch, _ = await watches.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=NIGHT)
    tomorrow = NIGHT + timedelta(days=1)

    firing = await watches.fire(owner, watch.id, seed=7, next_night=tomorrow)

    assert firing is not None
    assert firing.job is not None
    job = await jobs.get(owner, firing.job.id)
    assert (job.kind, job.status) == ("laboratory", JobStatus.QUEUED)
    assert dict(job.parameters) == {**SEARCH, "symbol": "ITX.MC", "frequency": "1d", "seed": 7}
    after = firing.watch
    assert (after.next_night, after.last_job, after.nights, after.skipped) == (
        tomorrow,
        job.id,
        1,
        0,
    )
    assert after.last_night is not None
    assert await watches.get(owner, watch.id) == after


async def test_a_night_is_skipped_while_the_search_before_has_not_finished(
    watch_stores: WatchStores, owner: str
) -> None:
    watches, jobs, _ = watch_stores
    watch, _ = await watches.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=NIGHT)
    first = await watches.fire(owner, watch.id, seed=1, next_night=NIGHT + timedelta(days=1))
    assert first is not None
    assert first.job is not None

    queued = await watches.fire(owner, watch.id, seed=2, next_night=NIGHT + timedelta(days=2))
    await jobs.start(owner, first.job.id)
    running = await watches.fire(owner, watch.id, seed=3, next_night=NIGHT + timedelta(days=3))
    await jobs.succeed(owner, first.job.id, {"done": True})
    finished = await watches.fire(owner, watch.id, seed=4, next_night=NIGHT + timedelta(days=4))

    assert queued is not None
    assert running is not None
    assert (queued.job, running.job) == (None, None)
    assert (running.watch.nights, running.watch.skipped) == (1, 2)
    assert running.watch.last_job == first.job.id
    assert finished is not None
    assert finished.job is not None
    assert (finished.watch.nights, finished.watch.skipped) == (2, 2)
    assert finished.watch.next_night == NIGHT + timedelta(days=4)
    assert len((await jobs.list(owner)).items) == 2


async def test_a_night_after_its_search_was_removed_queues_another(
    watch_stores: WatchStores, owner: str
) -> None:
    watches, jobs, _ = watch_stores
    watch, _ = await watches.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=NIGHT)
    first = await watches.fire(owner, watch.id, seed=1, next_night=NIGHT)
    assert first is not None
    assert first.job is not None
    await jobs.cancel(owner, first.job.id)
    await jobs.remove(owner, first.job.id)

    second = await watches.fire(owner, watch.id, seed=2, next_night=NIGHT)

    assert second is not None
    assert second.job is not None
    assert second.watch.nights == 2


async def test_a_removed_watch_has_no_more_nights(watch_stores: WatchStores, owner: str) -> None:
    watches, jobs, _ = watch_stores
    watch, _ = await watches.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=NIGHT)

    await watches.remove(owner, watch.id)

    assert await watches.fire(owner, watch.id, seed=1, next_night=NIGHT) is None
    assert (await jobs.list(owner)).items == ()
    assert await watches.list(owner) == ()
    with pytest.raises(RecordNotFoundError):
        await watches.get(owner, watch.id)
    with pytest.raises(RecordNotFoundError):
        await watches.remove(owner, watch.id)


async def test_a_night_with_a_negative_seed_is_refused(
    watch_stores: WatchStores, owner: str
) -> None:
    watches, jobs, _ = watch_stores
    watch, _ = await watches.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=NIGHT)

    with pytest.raises(DomainError, match="negative"):
        await watches.fire(owner, watch.id, seed=-1, next_night=NIGHT)
    assert (await jobs.list(owner)).items == ()
    assert await watches.get(owner, watch.id) == watch


async def test_one_owner_never_sees_anothers_watches(watch_stores: WatchStores, owner: str) -> None:
    watches, jobs, _ = watch_stores
    watch, _ = await watches.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=NIGHT)
    stranger = f"{owner}-other"

    assert await watches.list(stranger) == ()
    assert await watches.fire(stranger, watch.id, seed=1, next_night=NIGHT) is None
    with pytest.raises(RecordNotFoundError):
        await watches.get(stranger, watch.id)
    with pytest.raises(RecordNotFoundError):
        await watches.remove(stranger, watch.id)
    mine, created = await watches.watch(
        stranger, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=NIGHT
    )
    assert created
    assert mine.id != watch.id
    assert (await jobs.list(owner)).items == ()
    assert await watches.get(owner, watch.id) == watch


async def test_every_change_of_a_watch_leaves_an_entry_in_the_audit_log(
    watch_stores: WatchStores, owner: str
) -> None:
    watches, _, audit = watch_stores
    start = len(await audit.read(WATCH_STREAM, limit=100_000))
    watch, _ = await watches.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=NIGHT)
    await watches.watch(owner, "ITX.MC", Frequency.DAY_1, {"preset": "balanced"}, first_night=NIGHT)
    await watches.fire(owner, watch.id, seed=1, next_night=NIGHT)  # a job: its own stream
    await watches.remove(owner, watch.id)

    entries = [
        e for e in await audit.read(WATCH_STREAM, after=start, limit=100_000) if e.owner_id == owner
    ]

    assert [e.kind for e in entries] == ["watch.created", "watch.changed", "watch.removed"]
    market = {"id": str(watch.id), "symbol": "ITX.MC", "frequency": "1d"}
    assert [e.details for e in entries] == [
        {**market, "parameters": SEARCH},
        {**market, "parameters": {"preset": "balanced"}},
        market,
    ]
    assert (await audit.verify(WATCH_STREAM)).intact
