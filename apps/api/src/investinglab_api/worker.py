"""The worker: takes jobs from the queue and runs them (``investinglab-api worker``, ADR-0046).

It is the API's code in another process: the same settings, core, persistence and job kinds,
but instead of answering requests it waits on Procrastinate's queue (``LISTEN``/``NOTIFY``
on the same PostgreSQL) and runs each job with :func:`~investinglab_api.jobs.run_job`.

* **Two lanes.** The jobs that can take hours (a Laboratory search, a robustness battery:
  :data:`~investinglab_api.persistence.queue.LONG_KINDS`) have a lane of their own,
  ``INVESTINGLAB_API_WORKER_LONG_CONCURRENCY`` at once, so that they never hold the short
  ones, which run ``INVESTINGLAB_API_WORKER_CONCURRENCY`` at once.
* **A lost worker.** Workers send a heartbeat. Every minute a maintenance task puts back in
  the queue the jobs of a worker that stopped sending it (never those this process is
  running: after the machine sleeps its own heartbeat is late, not lost); their next start
  counts as another attempt, and a job that keeps losing its worker ends as
  ``job-interrupted``.
* **Stopping.** Ctrl+C, ``SIGTERM`` or, on Windows, Ctrl+Break (how ``just dev`` asks)
  stop taking jobs and give the running ones :data:`SHUTDOWN_SECONDS` to finish; those that
  do not go back to the queue, without spending an attempt, and start again with the worker.
* **A lane that stops on its own** (its database connection was lost) starts again after a
  pause, growing up to :data:`MAX_RESTART_SECONDS`, instead of ending the worker.
* **The data sources.** Every quarter of an hour, and once when it starts, it asks every
  source its canary and keeps the status of each (ADR-0047).
* **The direction calls.** Each call kept queues, for its owner, a resolution when it falls
  due; it resolves every call of that owner that is due, from bars downloaded afresh, and
  queues one retry while some call that was due is still pending (ADR-0070, ADR-0071).
* **The watched markets.** Each watch has its next night waiting in the queue; that night
  queues the watch's search with a new seed (or skips it while the last one runs) and the
  night after, at ``INVESTINGLAB_API_NIGHTLY_AT`` (ADR-0077). A night that fails is retried
  with growing waits; one whose worker was lost goes back to the queue like the jobs.
* **Traces.** With ``INVESTINGLAB_API_TRACING`` on, each attempt of a job is a ``process``
  span that continues the trace of the request that submitted it (ADR-0048).
"""

from __future__ import annotations

import asyncio
import contextlib
import secrets
import signal
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final
from uuid import UUID

from procrastinate import BaseRetryStrategy, RetryDecision, RetryStrategy
from procrastinate.exceptions import AlreadyEnqueued

from investinglab.config import configure_logging, get_logger
from investinglab.ports import NIGHT_SEEDS, JobStatus, next_night
from investinglab.toolkit import AsyncToolkit
from investinglab_api import telemetry
from investinglab_api.jobs import HANDLERS, run_job
from investinglab_api.jobs.sources import SOURCES_CRON, check_and_record
from investinglab_api.persistence import (
    Database,
    DatabaseStatus,
    SqlHeartbeatStore,
    SqlJobRepository,
    SqlPredictionStore,
    SqlSearchRegistry,
    SqlWatchStore,
    queue_app,
)
from investinglab_api.persistence.queue import (
    LONG_QUEUE,
    PREDICTIONS,
    QUEUE,
    REOPTIMIZE,
    RESOLVE_PREDICTIONS,
    RUN_JOB,
    WATCHES,
    retry_lock,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
    from typing import Any

    from procrastinate import App, JobContext
    from procrastinate.jobs import Job as QueuedJob
    from procrastinate.worker import Worker

    from investinglab.config import Settings
    from investinglab.ports import (
        HeartbeatStore,
        JobRepository,
        PredictionStore,
        SearchRegistry,
        WatchStore,
    )
    from investinglab_api.jobs import Handler
    from investinglab_api.settings import ApiSettings

__all__ = [
    "CHECK_SOURCES",
    "MAINTENANCE",
    "MAX_RESTART_SECONDS",
    "NIGHT_RETRIES",
    "RESOLVE_PREDICTIONS",
    "RESUME_AFTER_STOP",
    "RETRY_STALLED",
    "RUNNING_HERE",
    "SHUTDOWN_SECONDS",
    "Lane",
    "WorkerNotReadyError",
    "lanes",
    "register",
    "serve",
    "stop_signals",
    "track_running",
]

log = get_logger(__name__)

MAINTENANCE: Final = "maintenance"
"""Queue of the worker's own housekeeping."""

RETRY_STALLED: Final = "investinglab.retry_stalled"

CHECK_SOURCES: Final = "investinglab.check_sources"

SHUTDOWN_SECONDS: Final = 30.0
"""Time the running jobs get to finish when the worker is asked to stop."""

NIGHT_RETRIES: Final = RetryStrategy(max_attempts=8, wait=30, exponential_wait=3)
"""How a night that failed (a database that did not answer) is tried again: eight times, the
waits growing from half a minute to nearly two hours, about three hours in all."""

RESTART_SECONDS: Final = 5.0
"""First pause before a lane that stopped on its own starts again; it doubles each time."""

MAX_RESTART_SECONDS: Final = 60.0
"""Longest pause before a lane that keeps stopping on its own starts again."""

RUNNING_HERE: Final[set[int]] = set()
"""Queue ids of the jobs this process is running (:func:`track_running` keeps it)."""


class _ResumeAfterStop(BaseRetryStrategy):
    """Put back in the queue, at once, a job its stopping worker aborted; retry nothing else.

    A job aborted by a stopping worker ends in ``CancelledError``; any other failure of a
    job is recorded by the job itself (:func:`~investinglab_api.jobs.run_job`).
    """

    def get_retry_decision(
        self, *, exception: BaseException, job: QueuedJob
    ) -> RetryDecision | None:
        if isinstance(exception, asyncio.CancelledError):
            return RetryDecision(retry_in={"seconds": 0})
        return None


RESUME_AFTER_STOP: Final = _ResumeAfterStop()
"""The retry of the task that runs the jobs: only what a stopping worker aborted."""


async def track_running(
    call_next: Callable[[], Awaitable[Any]], context: JobContext, worker: Worker
) -> Any:  # noqa: ANN401 - whatever the task returns
    """Worker middleware: keep :data:`RUNNING_HERE` while a job runs in this process."""
    job_id = context.job.id
    if job_id is None:  # a job a worker runs has been queued: it has an id
        return await call_next()
    RUNNING_HERE.add(job_id)
    try:
        return await call_next()
    finally:
        RUNNING_HERE.discard(job_id)


class WorkerNotReadyError(Exception):
    """The worker cannot start: no database, one that does not answer, or one behind its schema."""


def register(
    app: App,
    repository: JobRepository,
    *,
    toolkit: AsyncToolkit,
    settings: ApiSettings,
    handlers: Mapping[str, Handler] = HANDLERS,
    heartbeats: HeartbeatStore | None = None,
    predictions: PredictionStore | None = None,
    searches: SearchRegistry | None = None,
    watches: WatchStore | None = None,
) -> App:
    """Teach Procrastinate's ``app`` the worker's tasks.

    Run a job, retry the stalled ones and, given where to keep them, check the sources,
    resolve the direction calls and run the nights of the watched markets.
    """

    @app.task(name=RUN_JOB, queue=QUEUE, retry=RESUME_AFTER_STOP)
    async def run(job_id: str, owner_id: str, trace: dict[str, str] | None = None) -> None:
        # Each attempt continues the trace of the request that submitted the job (ADR-0048).
        attributes = {**telemetry.messaging(QUEUE, "process"), "investinglab.job.id": job_id}
        with telemetry.span(
            f"process {QUEUE}", kind="consumer", attributes=attributes, parent=trace
        ) as span:
            job = await run_job(
                repository,
                handlers,
                toolkit=toolkit,
                settings=settings,
                owner=owner_id,
                job_id=UUID(job_id),
                predictions=predictions,
                searches=searches,
            )
            if job is None:
                span.set(**{"investinglab.job.status": "skipped"})
                return
            span.set(
                **{
                    "investinglab.job.kind": job.kind,
                    "investinglab.job.status": job.status.value,
                    "investinglab.job.attempt": job.attempts,
                }
            )
            if job.status is JobStatus.FAILED and job.error is not None:
                span.fail(f"{job.error.code}: {job.error.title}")

    @app.periodic(cron="* * * * *")
    @app.task(name=RETRY_STALLED, queue=MAINTENANCE, queueing_lock=RETRY_STALLED)
    async def retry_stalled(timestamp: int) -> None:  # every periodic task gets its instant
        for task in (RUN_JOB, REOPTIMIZE):
            for stalled in await app.job_manager.get_stalled_jobs(task_name=task):
                if stalled.id in RUNNING_HERE:  # alive: this process runs it
                    log.info("job_heartbeat_late", queue_job_id=stalled.id, task=task)
                    continue
                log.warning("job_worker_lost", queue_job_id=stalled.id, task=task)
                await app.job_manager.retry_job(stalled)

    if heartbeats is not None:
        store = heartbeats

        @app.periodic(cron=SOURCES_CRON)
        @app.task(name=CHECK_SOURCES, queue=MAINTENANCE, queueing_lock=CHECK_SOURCES)
        async def check_sources(timestamp: int) -> None:  # every periodic task gets its instant
            await check_and_record(toolkit, store)

    if predictions is not None:
        record = predictions

        @app.task(name=RESOLVE_PREDICTIONS, queue=PREDICTIONS)
        async def resolve_predictions(owner_id: str) -> None:
            settlement = await toolkit.settle_predictions(record, owner_id)
            if settlement.retry_at is None:
                return
            retry = app.configure_task(
                RESOLVE_PREDICTIONS,
                queue=PREDICTIONS,
                queueing_lock=retry_lock(owner_id),
                schedule_at=settlement.retry_at,
            )
            with contextlib.suppress(AlreadyEnqueued):  # one retry waits at a time
                await retry.defer_async(owner_id=owner_id)

    if watches is not None:
        watched = watches

        @app.task(name=REOPTIMIZE, queue=WATCHES, retry=NIGHT_RETRIES)
        async def reoptimize(owner_id: str, watch_id: str) -> None:
            night = next_night(datetime.now(UTC), settings.nightly_at)
            seed = secrets.randbelow(NIGHT_SEEDS)
            firing = await watched.fire(owner_id, UUID(watch_id), seed=seed, next_night=night)
            if firing is None:
                log.info("watch_gone", watch_id=watch_id)
            elif firing.job is None:
                log.info("night_skipped", watch_id=watch_id, next_night=night.isoformat())
            else:
                log.info(
                    "night_queued",
                    watch_id=watch_id,
                    job_id=str(firing.job.id),
                    next_night=night.isoformat(),
                )

    return app


@dataclass(frozen=True, slots=True)
class Lane:
    """One Procrastinate worker of the process: its name, the queues it takes and how many."""

    name: str
    queues: Sequence[str]
    concurrency: int


def lanes(settings: ApiSettings) -> tuple[Lane, Lane]:
    """The short lane (jobs, calls, nights and housekeeping) and the long one (searches)."""
    return (
        Lane(
            "investinglab-worker",
            (QUEUE, PREDICTIONS, WATCHES, MAINTENANCE),
            settings.worker_concurrency,
        ),
        Lane("investinglab-worker-long", (LONG_QUEUE,), settings.worker_long_concurrency),
    )


@contextlib.contextmanager
def stop_signals(stop: Callable[[], None]) -> Iterator[None]:
    """Call ``stop`` when the process is asked to stop, while in the block.

    Ctrl+C and ``SIGTERM``; on Windows, where Procrastinate handles no signal, Ctrl+C and
    Ctrl+Break (``CTRL_BREAK_EVENT``, the one a process can send another).
    """
    loop = asyncio.get_running_loop()
    if sys.platform == "win32":  # pragma: no cover - test_startup.py runs it on Windows
        numbers = (signal.SIGINT, signal.SIGBREAK)

        def handle(*_: object) -> None:
            loop.call_soon_threadsafe(stop)

        previous = {number: signal.signal(number, handle) for number in numbers}
        try:
            yield
        finally:
            for number, handler in previous.items():
                signal.signal(number, handler)
        return
    numbers = (signal.SIGINT, signal.SIGTERM)
    for number in numbers:
        loop.add_signal_handler(number, stop)
    try:
        yield
    finally:
        for number in numbers:
            loop.remove_signal_handler(number)


async def _supervise(app: App, lane: Lane, stop: asyncio.Event) -> None:
    """Run ``lane`` until ``stop``; start it again, after a pause, if it stops on its own."""
    pause = RESTART_SECONDS
    while True:
        try:
            await app.run_worker_async(
                name=lane.name,
                queues=list(lane.queues),
                concurrency=lane.concurrency,
                delete_jobs="successful",
                shutdown_graceful_timeout=SHUTDOWN_SECONDS,
                install_signal_handlers=False,  # stop_signals handles them, Windows included
                worker_middleware=[track_running],
            )
        except Exception:  # a lane that fails must not take the worker with it
            log.exception("worker_lane_failed", lane=lane.name, restart_in=pause)
        else:
            if stop.is_set():
                return
            log.warning("worker_lane_stopped", lane=lane.name, restart_in=pause)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=pause)
        if stop.is_set():
            return
        pause = min(2 * pause, MAX_RESTART_SECONDS)


async def _run_lanes(app: App, settings: ApiSettings, stop: asyncio.Event) -> None:
    """Run every lane until ``stop`` is set, then stop them, each one gracefully."""
    running = [
        asyncio.create_task(_supervise(app, lane, stop), name=lane.name) for lane in lanes(settings)
    ]
    finished = asyncio.create_task(stop.wait())
    await asyncio.wait([finished, *running], return_when=asyncio.FIRST_COMPLETED)
    for task in running:
        task.cancel()  # a Procrastinate worker cancelled stops gracefully
    finished.cancel()
    await asyncio.gather(*running, finished, return_exceptions=True)


async def serve(
    settings: ApiSettings, core: Settings, *, stop: asyncio.Event | None = None
) -> None:
    """Run the worker until it is asked to stop: a signal, or ``stop`` set.

    Raises:
        WorkerNotReadyError: There is no database, or it is not at this version's schema.
    """
    configure_logging(
        core.log_level, core.effective_log_format, processors=(telemetry.add_trace_context,)
    )
    if settings.database_url is None:
        msg = "Set INVESTINGLAB_API_DATABASE_URL: the jobs and their queue live in the database."
        raise WorkerNotReadyError(msg)
    traces = not telemetry.tracing_enabled()  # a process of its own: it stops what it starts
    telemetry.configure_tracing(settings.tracing, service="investinglab-worker")
    url = settings.database_url.get_secret_value()
    pool_size = settings.worker_concurrency + settings.worker_long_concurrency + 1
    database = Database(url, pool_size=pool_size)
    toolkit = AsyncToolkit.from_settings(core)
    try:
        status = await database.status()
        if status is DatabaseStatus.UNAVAILABLE:
            msg = (
                "The database does not answer at INVESTINGLAB_API_DATABASE_URL: is PostgreSQL "
                f"running (`uv run just db-up`) and is the URL right? ({database.last_error})"
            )
            raise WorkerNotReadyError(msg)
        if status is not DatabaseStatus.OK:
            msg = "The database is behind this version's schema: run `uv run just db-upgrade`."
            raise WorkerNotReadyError(msg)
        app = queue_app(url)
        register(
            app,
            SqlJobRepository(database, app),
            toolkit=toolkit,
            settings=settings,
            heartbeats=SqlHeartbeatStore(database),
            predictions=SqlPredictionStore(database, queue=app),
            searches=SqlSearchRegistry(database),
            watches=SqlWatchStore(database, app),
        )
        async with app.open_async():
            # The sources' status from the start, not a quarter of an hour later.
            with contextlib.suppress(AlreadyEnqueued):
                await app.configure_task(CHECK_SOURCES).defer_async(timestamp=int(time.time()))
            log.info(
                "worker_started",
                concurrency=settings.worker_concurrency,
                long_concurrency=settings.worker_long_concurrency,
            )
            requested = stop or asyncio.Event()
            with stop_signals(requested.set):
                await _run_lanes(app, settings, requested)
    finally:
        await toolkit.aclose()
        await database.dispose()
        log.info("worker_stopped")
        if traces:
            telemetry.shutdown_tracing()
