"""The worker on PostgreSQL: Procrastinate's real queue, the application's restricted role.

These are G0b's acceptance tests: a long job is submitted, read while it waits, run by a
worker and read again finished; a job and its place in the queue are written together or
not at all; a job whose worker vanished goes back to the queue.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, time, timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from procrastinate.jobs import Job

from investinglab.analytics.direction import Call, Verdict
from investinglab.domain.predictions import PredictionRecord, Status, outcome_closes
from investinglab.domain.time import Frequency
from investinglab.ports import NIGHT_SEEDS, PAUSED, JobStatus
from investinglab.services.predictions import Settlement
from investinglab_api import worker
from investinglab_api.__main__ import main
from investinglab_api.app import create_app
from investinglab_api.jobs import HANDLERS, JobContext
from investinglab_api.persistence import (
    Database,
    SqlJobRepository,
    SqlPredictionStore,
    SqlWatchStore,
    queue_app,
)
from investinglab_api.persistence import jobs as jobs_module
from investinglab_api.persistence.queue import (
    LONG_KINDS,
    LONG_QUEUE,
    PREDICTIONS,
    QUEUE,
    REOPTIMIZE,
    RESOLVE_PREDICTIONS,
    RUN_JOB,
    WATCHES,
    conninfo,
    queue_of,
    retry_lock,
    watch_lock,
)
from investinglab_api.settings import ApiSettings, get_api_settings

if TYPE_CHECKING:
    from collections.abc import Callable

    from investinglab.config import Settings
    from investinglab.ports import JsonValue
    from investinglab.toolkit import AsyncToolkit

    type Body = dict[str, object]

pytestmark = pytest.mark.integration

PARAMETERS: dict[str, JsonValue] = {"n_paths": 500, "horizon": 20, "seed": 3}


def _queue_rows(postgres: dict[str, str], job_id: str) -> list[tuple[str, str]]:
    with psycopg.connect(conninfo(postgres["owner"])) as connection:
        return [
            (str(status), str(task))
            for status, task in connection.execute(
                "SELECT status, task_name FROM procrastinate_jobs WHERE args->>'job_id' = %s",
                (job_id,),
            )
        ]


async def _work(postgres: dict[str, str], toolkit: AsyncToolkit, database: Database) -> None:
    """Run a real worker until the queue is empty."""
    app = queue_app(postgres["app"])
    worker.register(app, SqlJobRepository(database, app), toolkit=toolkit, settings=ApiSettings())
    async with app.open_async():
        await app.run_worker_async(
            queues=[QUEUE], wait=False, install_signal_handlers=False, delete_jobs="successful"
        )


async def test_a_submitted_job_is_queued_in_the_same_transaction(
    postgres: dict[str, str], database: Database
) -> None:
    jobs = SqlJobRepository(database, queue_app(postgres["app"]))
    owner = f"owner-{uuid4().hex[:8]}"

    job = await jobs.submit(owner, "simulation", PARAMETERS)

    assert _queue_rows(postgres, str(job.id)) == [("todo", RUN_JOB)]


async def test_a_job_that_cannot_be_recorded_is_not_queued(
    postgres: dict[str, str], database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs = SqlJobRepository(database, queue_app(postgres["app"]))
    owner = f"owner-{uuid4().hex[:8]}"

    async def broken(*_: object, **__: object) -> None:
        msg = "the audit log refused the entry"
        raise RuntimeError(msg)

    monkeypatch.setattr(jobs_module, "append_entry", broken)
    with pytest.raises(RuntimeError, match="audit log"):
        await jobs.submit(owner, "simulation", PARAMETERS)

    assert (await jobs.list(owner)).items == ()
    with psycopg.connect(conninfo(postgres["owner"])) as connection:
        queued = connection.execute(
            "SELECT count(*) FROM procrastinate_jobs WHERE args->>'owner_id' = %s", (owner,)
        ).fetchone()
    assert queued == (0,)  # rolled back with the job


async def test_the_api_queues_a_job_a_worker_runs_and_the_api_reads_finished(
    postgres: dict[str, str],
    toolkit: AsyncToolkit,
    core_settings: Settings,
    database: Database,
    portfolio: Callable[..., Body],
) -> None:
    owner = f"owner-{uuid4().hex[:8]}"
    settings = ApiSettings(database_url=postgres["app"], local_owner=owner)  # type: ignore[arg-type]
    body = {"portfolio": portfolio(), **PARAMETERS}

    with TestClient(create_app(settings, core_settings=core_settings, toolkit=toolkit)) as client:
        submitted = client.post("/api/v1/jobs/simulations", json=body)
        location = submitted.headers["Location"]
        waiting = client.get(location)
        assert client.portal is not None
        client.portal.call(_work, postgres, toolkit, database)
        finished = client.get(location)
        direct = client.post("/api/v1/simulations", json=body).json()

    assert submitted.status_code == 202
    assert (waiting.json()["status"], waiting.headers["Retry-After"]) == ("queued", "1")
    job = finished.json()
    assert (job["status"], job["attempts"], job["progress"]) == ("succeeded", 1, 1.0)
    assert job["result"] == direct
    assert _queue_rows(postgres, job["id"]) == []  # done: the queue forgets it


async def test_a_job_whose_worker_vanished_goes_back_to_the_queue(
    postgres: dict[str, str], toolkit: AsyncToolkit, database: Database
) -> None:
    app = queue_app(postgres["app"])
    jobs = SqlJobRepository(database, app)
    worker.register(app, jobs, toolkit=toolkit, settings=ApiSettings())
    owner = f"owner-{uuid4().hex[:8]}"
    job = await jobs.submit(owner, "simulation", PARAMETERS)
    await jobs.start(owner, job.id)
    with psycopg.connect(conninfo(postgres["owner"])) as connection:  # a worker that died
        (dead,) = connection.execute(
            "INSERT INTO procrastinate_workers (last_heartbeat) "
            "VALUES (now() - interval '1 hour') RETURNING id"
        ).fetchone() or (None,)
        connection.execute(
            "UPDATE procrastinate_jobs SET status = 'doing', worker_id = %s "
            "WHERE args->>'job_id' = %s",
            (dead, str(job.id)),
        )

    async with app.open_async():
        await app.tasks[worker.RETRY_STALLED].func(timestamp=0)

    assert _queue_rows(postgres, str(job.id)) == [("todo", RUN_JOB)]
    assert (await jobs.get(owner, job.id)).status is JobStatus.RUNNING  # it will start again


async def test_a_job_this_process_runs_is_late_not_lost(
    postgres: dict[str, str], toolkit: AsyncToolkit, database: Database
) -> None:
    app = queue_app(postgres["app"])
    jobs = SqlJobRepository(database, app)
    worker.register(app, jobs, toolkit=toolkit, settings=ApiSettings())
    owner = f"owner-{uuid4().hex[:8]}"
    job = await jobs.submit(owner, "simulation", PARAMETERS)
    await jobs.start(owner, job.id)
    with psycopg.connect(conninfo(postgres["owner"])) as connection:  # a machine that slept
        (late,) = connection.execute(
            "INSERT INTO procrastinate_workers (last_heartbeat) "
            "VALUES (now() - interval '1 hour') RETURNING id"
        ).fetchone() or (None,)
        (queued,) = connection.execute(
            "UPDATE procrastinate_jobs SET status = 'doing', worker_id = %s "
            "WHERE args->>'job_id' = %s RETURNING id",
            (late, str(job.id)),
        ).fetchone() or (None,)

    worker.RUNNING_HERE.add(queued)
    try:
        async with app.open_async():
            await app.tasks[worker.RETRY_STALLED].func(timestamp=0)
    finally:
        worker.RUNNING_HERE.discard(queued)

    assert _queue_rows(postgres, str(job.id)) == [("doing", RUN_JOB)]  # left alone


async def test_a_stopping_worker_puts_its_job_back_without_spending_an_attempt(
    postgres: dict[str, str], toolkit: AsyncToolkit, database: Database
) -> None:
    app = queue_app(postgres["app"])
    jobs = SqlJobRepository(database, app)
    owner = f"owner-{uuid4().hex[:8]}"
    started = asyncio.Event()

    async def waiting(context: JobContext) -> JsonValue:
        if context.owner != owner:
            return "another test's job, left in the queue"
        started.set()
        await asyncio.sleep(60)
        return "never"

    worker.register(
        app, jobs, toolkit=toolkit, settings=ApiSettings(), handlers={"simulation": waiting}
    )
    job = await jobs.submit(owner, "simulation", PARAMETERS)

    async with app.open_async():
        running = asyncio.create_task(
            app.run_worker_async(
                queues=[QUEUE],
                install_signal_handlers=False,
                shutdown_graceful_timeout=0.1,
                worker_middleware=[worker.track_running],
            )
        )
        await asyncio.wait_for(started.wait(), timeout=10)
        assert len(worker.RUNNING_HERE) == 1
        running.cancel()  # what a signal does: a graceful stop
        with pytest.raises(asyncio.CancelledError):
            await running

    stored = await jobs.get(owner, job.id)
    assert (stored.status, stored.stage, stored.attempts) == (JobStatus.QUEUED, PAUSED, 0)
    assert _queue_rows(postgres, str(job.id)) == [("todo", RUN_JOB)]  # it starts again
    assert set() == worker.RUNNING_HERE


def test_only_what_a_stopping_worker_aborted_is_retried() -> None:
    queued = Job(id=1, queue="jobs", lock=None, queueing_lock=None, task_name=RUN_JOB)

    resumed = worker.RESUME_AFTER_STOP.get_retry_decision(
        exception=asyncio.CancelledError(), job=queued
    )

    assert resumed is not None
    assert worker.RESUME_AFTER_STOP.get_retry_decision(exception=ValueError(), job=queued) is None


def test_the_long_jobs_have_a_lane_of_their_own() -> None:
    short, long = worker.lanes(ApiSettings(worker_concurrency=3, worker_long_concurrency=2))

    assert (tuple(short.queues), short.concurrency) == (
        (QUEUE, PREDICTIONS, WATCHES, worker.MAINTENANCE),
        3,
    )
    assert (tuple(long.queues), long.concurrency) == ((LONG_QUEUE,), 2)
    assert set(HANDLERS) >= LONG_KINDS
    assert {queue_of(kind) for kind in HANDLERS} == {QUEUE, LONG_QUEUE}
    assert queue_of("laboratory") == LONG_QUEUE
    assert queue_of("simulation") == QUEUE


async def test_a_long_job_is_queued_in_the_long_lane(
    postgres: dict[str, str], database: Database
) -> None:
    jobs = SqlJobRepository(database, queue_app(postgres["app"]))
    owner = f"owner-{uuid4().hex[:8]}"

    job = await jobs.submit(owner, "laboratory", {"symbol": "BARS.MC"})

    with psycopg.connect(conninfo(postgres["owner"])) as connection:
        queues = connection.execute(
            "SELECT queue_name FROM procrastinate_jobs WHERE args->>'job_id' = %s",
            (str(job.id),),
        ).fetchall()
    assert queues == [(LONG_QUEUE,)]


async def test_a_lane_that_stops_on_its_own_starts_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stop = asyncio.Event()
    runs: list[str] = []

    async def run_worker_async(self: object, **options: object) -> None:
        runs.append(str(options["name"]))
        if len(runs) == 1:
            return  # a side task failed: the lane stopped by itself
        if len(runs) == 2:
            msg = "the database does not answer"
            raise OSError(msg)
        stop.set()

    monkeypatch.setattr("procrastinate.App.run_worker_async", run_worker_async)
    monkeypatch.setattr(worker, "RESTART_SECONDS", 0.01)
    lane = worker.Lane("lane", (QUEUE,), 1)

    await asyncio.wait_for(worker._supervise(queue_app("postgresql://-"), lane, stop), timeout=5)

    assert runs == ["lane", "lane", "lane"]


def test_the_worker_needs_a_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INVESTINGLAB_API_DATABASE_URL", raising=False)
    get_api_settings.cache_clear()
    try:
        assert main(["worker"]) == 2
    finally:
        get_api_settings.cache_clear()


def test_the_worker_command_reports_how_it_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    outcomes: list[BaseException | None] = [None, KeyboardInterrupt()]

    async def serve(*_: object) -> None:
        outcome = outcomes.pop(0)
        if outcome is not None:
            raise outcome

    monkeypatch.setattr(worker, "serve", serve)

    assert main(["worker"]) == 0  # stopped on its own
    assert main(["worker"]) == 130  # Ctrl+C


async def test_the_worker_refuses_a_database_behind_its_schema(
    postgres: dict[str, str], core_settings: Settings
) -> None:
    unmigrated = postgres["owner"].rsplit("/", 1)[0] + "/postgres"
    settings = ApiSettings(database_url=unmigrated)  # type: ignore[arg-type]

    with pytest.raises(worker.WorkerNotReadyError, match="db-upgrade"):
        await worker.serve(settings, core_settings)


async def test_the_worker_serves_both_lanes_and_closes_what_it_opened(
    postgres: dict[str, str], core_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    stop = asyncio.Event()
    started: list[dict[str, object]] = []

    async def run_worker_async(self: object, **options: object) -> None:
        started.append({**options, "tasks": sorted(self.tasks)})  # type: ignore[attr-defined]
        if len(started) == len(worker.lanes(settings)):
            stop.set()  # asked to stop once every lane has started
        await stop.wait()

    monkeypatch.setattr("procrastinate.App.run_worker_async", run_worker_async)
    settings = ApiSettings(database_url=postgres["app"], worker_concurrency=3)  # type: ignore[arg-type]

    await asyncio.wait_for(worker.serve(settings, core_settings, stop=stop), timeout=30)

    short, long = sorted(started, key=lambda options: str(options["name"]))
    assert short["queues"] == [QUEUE, PREDICTIONS, WATCHES, worker.MAINTENANCE]
    assert (short["concurrency"], short["delete_jobs"]) == (3, "successful")
    assert (long["queues"], long["concurrency"]) == ([LONG_QUEUE], 1)
    for lane in (short, long):
        assert lane["shutdown_graceful_timeout"] == worker.SHUTDOWN_SECONDS
        assert lane["install_signal_handlers"] is False
        assert lane["worker_middleware"] == [worker.track_running]
    tasks = {RUN_JOB, worker.RETRY_STALLED, worker.CHECK_SOURCES, RESOLVE_PREDICTIONS, REOPTIMIZE}
    assert tasks <= set(short["tasks"])  # type: ignore[call-overload]
    with psycopg.connect(conninfo(postgres["owner"])) as connection:  # checked from the start
        waiting = connection.execute(
            "SELECT queue_name FROM procrastinate_jobs WHERE task_name = %s AND status = 'todo'",
            (worker.CHECK_SOURCES,),
        ).fetchall()
    assert waiting == [(worker.MAINTENANCE,)]


# ── The direction calls (ADR-0070, ADR-0071) ──────────────────────────


def _resolutions(postgres: dict[str, str], owner: str) -> list[tuple[str, str, datetime, str]]:
    """The owner's resolutions in the queue: status, queue, when and queueing lock."""
    with psycopg.connect(conninfo(postgres["owner"])) as connection:
        return [
            (str(status), str(queue), at, str(lock))
            for status, queue, at, lock in connection.execute(
                "SELECT status, queue_name, scheduled_at, coalesce(queueing_lock, '') "
                "FROM procrastinate_jobs WHERE task_name = %s AND args->>'owner_id' = %s "
                "ORDER BY id",
                (RESOLVE_PREDICTIONS, owner),
            )
        ]


async def _call(toolkit: AsyncToolkit, *, back: int, horizon: int = 5) -> PredictionRecord:
    """A call on the SYNTHETIC BARS.MC, ``back`` sessions before its last one."""
    closes = outcome_closes(await toolkit.series("BARS.MC"))
    return PredictionRecord(
        symbol="BARS.MC",
        frequency=Frequency.DAY_1,
        horizon=horizon,
        bar=closes.index[-back],
        close=float(closes.iloc[-back]),
        call=Call.UP,
        probability=0.6,
        verdict=Verdict.WEAK,
        promised=0.55,
        made_at=datetime.now(UTC),
    )


async def test_a_kept_call_queues_its_resolution_when_due_in_the_same_transaction(
    postgres: dict[str, str], database: Database, toolkit: AsyncToolkit
) -> None:
    store = SqlPredictionStore(database, queue=queue_app(postgres["app"]))
    owner = f"owner-{uuid4().hex[:8]}"
    record = await _call(toolkit, back=10)

    _, new = await store.record(owner, record)
    _, again = await store.record(owner, record)  # a reload: the first call stays

    assert (new, again) == (True, False)
    assert _resolutions(postgres, owner) == [("todo", PREDICTIONS, record.due, "")]


async def test_a_call_whose_resolution_cannot_be_queued_is_not_kept(
    database: Database, toolkit: AsyncToolkit
) -> None:
    class Broken:
        def configure_task(self, *_: object, **__: object) -> None:
            msg = "the queue refused the task"
            raise RuntimeError(msg)

    store = SqlPredictionStore(database, queue=Broken())  # type: ignore[arg-type]
    owner = f"owner-{uuid4().hex[:8]}"

    with pytest.raises(RuntimeError, match="queue refused"):
        await store.record(owner, await _call(toolkit, back=10))

    assert await store.pending(owner) == ()  # rolled back with the task


async def test_the_worker_resolves_an_owners_due_calls(
    postgres: dict[str, str], database: Database, toolkit: AsyncToolkit
) -> None:
    app = queue_app(postgres["app"])
    store = SqlPredictionStore(database, queue=app)
    worker.register(
        app,
        SqlJobRepository(database, app),
        toolkit=toolkit,
        settings=ApiSettings(),
        predictions=store,
    )
    owner = f"owner-{uuid4().hex[:8]}"
    await store.record(owner, await _call(toolkit, back=10))
    await store.record(owner, await _call(toolkit, back=10, horizon=1))

    async with app.open_async():
        await app.tasks[RESOLVE_PREDICTIONS].func(owner_id=owner)

    outcomes = [resolution.status for _, resolution in await store.history(owner)]
    assert outcomes == [Status.RESOLVED, Status.RESOLVED]
    assert await store.pending(owner) == ()
    assert len(_resolutions(postgres, owner)) == 2  # theirs; nothing pending: no retry


async def test_calls_still_pending_after_they_were_due_wait_for_one_retry(
    postgres: dict[str, str],
    database: Database,
    toolkit: AsyncToolkit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = queue_app(postgres["app"])
    store = SqlPredictionStore(database, queue=app)
    worker.register(
        app,
        SqlJobRepository(database, app),
        toolkit=toolkit,
        settings=ApiSettings(),
        predictions=store,
    )
    owner = f"owner-{uuid4().hex[:8]}"
    later = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=1)

    async def settle(*_: object) -> Settlement:
        return Settlement(pending=1, retry_at=later)

    monkeypatch.setattr(toolkit, "settle_predictions", settle)
    async with app.open_async():
        await app.tasks[RESOLVE_PREDICTIONS].func(owner_id=owner)
        await app.tasks[RESOLVE_PREDICTIONS].func(owner_id=owner)  # one retry waits at a time

    assert _resolutions(postgres, owner) == [("todo", PREDICTIONS, later, retry_lock(owner))]


# ── The watched markets (ADR-0077) ────────────────────────────────────


def _nights(postgres: dict[str, str], watch: UUID) -> list[tuple[str, str, datetime, str]]:
    """The watch's nights in the queue: status, queue, when and queueing lock."""
    with psycopg.connect(conninfo(postgres["owner"])) as connection:
        return [
            (str(status), str(queue), at, str(lock))
            for status, queue, at, lock in connection.execute(
                "SELECT status, queue_name, scheduled_at, coalesce(queueing_lock, '') "
                "FROM procrastinate_jobs WHERE task_name = %s AND args->>'watch_id' = %s "
                "ORDER BY id",
                (REOPTIMIZE, str(watch)),
            )
        ]


SEARCH: dict[str, JsonValue] = {"preset": "fast", "direction": "long"}


async def test_a_watch_arms_its_night_in_the_same_transaction(
    postgres: dict[str, str], database: Database
) -> None:
    store = SqlWatchStore(database, queue_app(postgres["app"]))
    owner = f"owner-{uuid4().hex[:8]}"
    night = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=3)

    watch, _ = await store.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=night)
    later = night + timedelta(days=1)
    await store.watch(owner, "ITX.MC", Frequency.DAY_1, {"preset": "balanced"}, first_night=later)

    assert _nights(postgres, watch.id) == [("todo", WATCHES, night, watch_lock(watch.id))]


async def test_a_watch_whose_night_cannot_be_armed_is_not_kept(database: Database) -> None:
    class Broken:
        def configure_task(self, *_: object, **__: object) -> None:
            msg = "the queue refused the task"
            raise RuntimeError(msg)

    store = SqlWatchStore(database, Broken())  # type: ignore[arg-type]
    owner = f"owner-{uuid4().hex[:8]}"

    with pytest.raises(RuntimeError, match="queue refused"):
        await store.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=datetime.now(UTC))

    assert await store.list(owner) == ()  # rolled back with its night


async def test_the_worker_runs_a_night_and_arms_the_next(
    postgres: dict[str, str], database: Database, toolkit: AsyncToolkit
) -> None:
    app = queue_app(postgres["app"])
    store = SqlWatchStore(database, app)
    jobs = SqlJobRepository(database, app)
    settings = ApiSettings(nightly_at=time(3, 0))
    worker.register(app, jobs, toolkit=toolkit, settings=settings, watches=store)
    owner = f"owner-{uuid4().hex[:8]}"
    due = datetime.now(UTC) - timedelta(minutes=1)  # its night has come
    watch, _ = await store.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=due)

    async with app.open_async():
        await app.run_worker_async(
            queues=[WATCHES], wait=False, install_signal_handlers=False, delete_jobs="successful"
        )
        night = await store.get(owner, watch.id)
        # Run again, as after a lost worker: its search is still queued, so it skips.
        await app.tasks[REOPTIMIZE].func(owner_id=owner, watch_id=str(watch.id))

    after = await store.get(owner, watch.id)
    assert (night.nights, night.skipped, after.nights, after.skipped) == (1, 0, 1, 1)
    assert night.last_job is not None
    job = await jobs.get(owner, night.last_job)
    assert (job.kind, job.status, job.parameters["symbol"]) == (
        "laboratory",
        JobStatus.QUEUED,
        "ITX.MC",
    )
    assert 0 <= int(job.parameters["seed"]) < NIGHT_SEEDS  # type: ignore[arg-type]
    assert _queue_rows(postgres, str(job.id)) == [("todo", RUN_JOB)]  # one search, never two
    assert after.next_night.timetz() == time(3, 0, tzinfo=UTC)
    assert datetime.now(UTC) < after.next_night <= datetime.now(UTC) + timedelta(days=1)
    assert _nights(postgres, watch.id) == [
        ("todo", WATCHES, after.next_night, watch_lock(watch.id))
    ]


async def test_a_watch_removed_ends_its_nights(
    postgres: dict[str, str], database: Database, toolkit: AsyncToolkit
) -> None:
    app = queue_app(postgres["app"])
    store = SqlWatchStore(database, app)
    jobs = SqlJobRepository(database, app)
    worker.register(app, jobs, toolkit=toolkit, settings=ApiSettings(), watches=store)
    owner = f"owner-{uuid4().hex[:8]}"
    due = datetime.now(UTC) - timedelta(minutes=1)
    watch, _ = await store.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=due)
    await store.remove(owner, watch.id)

    async with app.open_async():
        await app.run_worker_async(
            queues=[WATCHES], wait=False, install_signal_handlers=False, delete_jobs="successful"
        )

    assert _nights(postgres, watch.id) == []  # it ran, found nothing and armed nothing
    assert (await jobs.list(owner)).items == ()


async def test_a_night_whose_worker_vanished_goes_back_to_the_queue(
    postgres: dict[str, str], toolkit: AsyncToolkit, database: Database
) -> None:
    app = queue_app(postgres["app"])
    store = SqlWatchStore(database, app)
    worker.register(
        app, SqlJobRepository(database, app), toolkit=toolkit, settings=ApiSettings(), watches=store
    )
    owner = f"owner-{uuid4().hex[:8]}"
    night = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=1)
    watch, _ = await store.watch(owner, "ITX.MC", Frequency.DAY_1, SEARCH, first_night=night)
    with psycopg.connect(conninfo(postgres["owner"])) as connection:  # a worker that died
        (dead,) = connection.execute(
            "INSERT INTO procrastinate_workers (last_heartbeat) "
            "VALUES (now() - interval '1 hour') RETURNING id"
        ).fetchone() or (None,)
        connection.execute(
            "UPDATE procrastinate_jobs SET status = 'doing', worker_id = %s "
            "WHERE task_name = %s AND args->>'watch_id' = %s",
            (dead, REOPTIMIZE, str(watch.id)),
        )

    async with app.open_async():
        await app.tasks[worker.RETRY_STALLED].func(timestamp=0)

    assert [(status, queue) for status, queue, _, _ in _nights(postgres, watch.id)] == [
        ("todo", WATCHES)
    ]
