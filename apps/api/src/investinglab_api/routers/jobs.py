"""Background jobs: submitted with ``202 Accepted`` and a ``Location`` to read until finished.

Work too long for a request (a large Monte Carlo, a backtest, a strategy's robustness, its
retests, its parameter space or its conviction, a search of the Laboratory, the direction
model, the verdict of an incubation) is submitted here
and run by a worker (``investinglab-api worker``). Reading the job shows its progress, and
its result once it succeeds.
"""

from __future__ import annotations

from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from investinglab.domain.costs import cost_profile
from investinglab.ports import JobStatus
from investinglab_api import use_cases
from investinglab_api.dependencies import (
    IncubationsDep,
    JobsDep,
    OwnerDep,
    PortfolioIncubationsDep,
    SettingsDep,
    at_most,
)
from investinglab_api.jobs import (
    BACKTEST,
    CONVICTION,
    DIRECTION,
    INCUBATION,
    LABORATORY,
    PARAMETER_SPACE,
    PORTFOLIO_INCUBATION,
    RETESTS,
    ROBUSTNESS,
    SIMULATION,
)
from investinglab_api.mappers import (
    JobDetail,
    backtest_job_out,
    conviction_job_out,
    direction_job_out,
    incubation_job_out,
    incubation_job_parameters,
    job_detail_out,
    job_page,
    laboratory_job_out,
    parameter_space_job_out,
    portfolio_incubation_job_out,
    portfolio_incubation_job_parameters,
    retests_job_out,
    robustness_job_out,
    simulation_job_out,
)
from investinglab_api.routers import problems
from investinglab_api.schemas.analysis import SimulationIn
from investinglab_api.schemas.backtest import BacktestIn
from investinglab_api.schemas.conviction import ConvictionIn
from investinglab_api.schemas.direction import DirectionIn
from investinglab_api.schemas.incubation import IncubationJobIn
from investinglab_api.schemas.jobs import (
    BacktestJobOut,
    ConvictionJobOut,
    DirectionJobOut,
    IncubationJobOut,
    JobDetailOut,
    JobPage,
    LaboratoryJobOut,
    ParameterSpaceJobOut,
    PortfolioIncubationJobOut,
    RetestsJobOut,
    RobustnessJobOut,
    SimulationJobOut,
)
from investinglab_api.schemas.laboratory import LaboratoryIn
from investinglab_api.schemas.parameter_space import ParameterSpaceIn
from investinglab_api.schemas.portfolio_incubation import PortfolioIncubationJobIn
from investinglab_api.schemas.retests import RetestsIn
from investinglab_api.schemas.robustness import RobustnessIn

__all__ = ["router"]

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])

NO_DATABASE: Final = "The API runs without a database, or the database is not answering."
NOT_FOUND: Final = "The owner has no such job."
POLL_SECONDS: Final = "1"
"""``Retry-After`` of a job that has not finished: when reading it again is worth it."""


def _poll_hint(response: Response, status: JobStatus) -> None:
    if not status.finished:
        response.headers["Retry-After"] = POLL_SECONDS


@router.post(
    "/simulations",
    summary="Run a Monte Carlo simulation in the background",
    status_code=202,
    response_model=SimulationJobOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def submit_simulation(  # noqa: PLR0917 - FastAPI injects them by name
    body: SimulationIn,
    request: Request,
    response: Response,
    owner: OwnerDep,
    jobs: JobsDep,
    settings: SettingsDep,
) -> SimulationJobOut:
    """Queue a simulation that may be larger than `POST /api/v1/simulations` allows.

    The answer is the job, queued; read its `Location` until `status` is `succeeded`
    (its `result` is then what the synchronous endpoint answers) or `failed` (its `error`).
    """
    at_most(body.portfolio.holdings, settings.max_symbols, "holdings")
    at_most(body.n_paths, settings.max_job_paths, "paths")
    at_most(body.horizon, settings.max_horizon, "periods of horizon")
    body.to_config()  # the domain's rules (memory bound...) fail now, not in the worker
    job = await jobs.submit(owner.owner_id, SIMULATION, body.model_dump(mode="json"))
    response.headers["Location"] = str(request.url_for("read_job", job_id=job.id))
    _poll_hint(response, job.status)
    return simulation_job_out(job)


@router.post(
    "/backtests",
    summary="Backtest a strategy in the background",
    status_code=202,
    response_model=BacktestJobOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def submit_backtest(
    body: BacktestIn, request: Request, response: Response, owner: OwnerDep, jobs: JobsDep
) -> BacktestJobOut:
    """Queue a backtest of a strategy on one symbol, with the costs of its market (ADR-0051).

    The strategy and the cost profile are checked now: an invalid one answers `422` before
    anything is queued. Read its `Location` until `status` is `succeeded` (its `result` is
    what trading the strategy did) or `failed` (its `error`: no data, a market it cannot
    trade...).
    """
    body.to_strategy()  # the core's rules fail now, not in the worker
    if body.profile is not None:
        cost_profile(body.profile)
    job = await jobs.submit(owner.owner_id, BACKTEST, body.model_dump(mode="json"))
    response.headers["Location"] = str(request.url_for("read_job", job_id=job.id))
    _poll_hint(response, job.status)
    return backtest_job_out(job)


@router.post(
    "/robustness",
    summary="Test a strategy's robustness in the background",
    status_code=202,
    response_model=RobustnessJobOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def submit_robustness(
    body: RobustnessIn, request: Request, response: Response, owner: OwnerDep, jobs: JobsDep
) -> RobustnessJobOut:
    """Queue every robustness control of a strategy and its verdict (ADR-0055).

    Its neighbours, its walk-forward, its trade bootstrap, its permutation test and its bias
    checks: from tens to hundreds of backtests, as the `preset` says. The strategy and the
    cost profile are checked now. Read its `Location` until `status` is `succeeded` (its
    `result` has the score, the verdict and every control's figures) or `failed`.
    """
    body.to_strategy()  # the core's rules fail now, not in the worker
    if body.profile is not None:
        cost_profile(body.profile)
    job = await jobs.submit(owner.owner_id, ROBUSTNESS, body.model_dump(mode="json"))
    response.headers["Location"] = str(request.url_for("read_job", job_id=job.id))
    _poll_hint(response, job.status)
    return robustness_job_out(job)


@router.post(
    "/retests",
    summary="Run a strategy's retest cascade in the background",
    status_code=202,
    response_model=RetestsJobOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def submit_retests(
    body: RetestsIn, request: Request, response: Response, owner: OwnerDep, jobs: JobsDep
) -> RetestsJobOut:
    """Queue the retest cascade of a strategy: what its result depends on (ADR-0063).

    The same backtest on histories with noise on the prices, with the history started later
    and against its neighbours; its trades missed at random, its profit in ten equal periods
    and its result by volatility regime: about thirty backtests. The strategy and the cost
    profile are checked now. Read its `Location` until `status` is `succeeded` (its `result`
    says which retests it passed, failed or could not measure, with their figures) or
    `failed`.
    """
    body.to_strategy()  # the core's rules fail now, not in the worker
    if body.profile is not None:
        cost_profile(body.profile)
    job = await jobs.submit(owner.owner_id, RETESTS, body.model_dump(mode="json"))
    response.headers["Location"] = str(request.url_for("read_job", job_id=job.id))
    _poll_hint(response, job.status)
    return retests_job_out(job)


@router.post(
    "/parameter-space",
    summary="Backtest a strategy's whole parameter space in the background",
    status_code=202,
    response_model=ParameterSpaceJobOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def submit_parameter_space(
    body: ParameterSpaceIn, request: Request, response: Response, owner: OwnerDep, jobs: JobsDep
) -> ParameterSpaceJobOut:
    """Queue SPP for a strategy: the median of its whole parameter space (ADR-0064).

    Every number the Laboratory searches moves over a grid of `points` values within its
    range; up to `max_combos` combinations, drawn at random (`seed`) from a larger grid, are
    backtested with the strategy's market. The strategy and the cost profile are checked now.
    Read its `Location` until `status` is `succeeded` (its `result` sets the median Sharpe
    ratio against the best and against the strategy's own) or `failed`.
    """
    body.to_strategy()  # the core's rules fail now, not in the worker
    if body.profile is not None:
        cost_profile(body.profile)
    job = await jobs.submit(owner.owner_id, PARAMETER_SPACE, body.model_dump(mode="json"))
    response.headers["Location"] = str(request.url_for("read_job", job_id=job.id))
    _poll_hint(response, job.status)
    return parameter_space_job_out(job)


@router.post(
    "/conviction",
    summary="Size a strategy by its meta-model's conviction in the background",
    status_code=202,
    response_model=ConvictionJobOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def submit_conviction(
    body: ConvictionIn, request: Request, response: Response, owner: OwnerDep, jobs: JobsDep
) -> ConvictionJobOut:
    """Queue a strategy's conviction overlay: where its signals are right (ADR-0066).

    Each entry signal is labelled by the triple barrier (target, stop or time; ADR-0065), a
    forest learns from the market's state when the signal is right, and it is judged on the
    last trades it did not see. If it is right beyond luck, its probability sizes each signal
    of that stretch, and the strategy is backtested there with and without it. The strategy
    and the cost profile are checked now. Read its `Location` until `status` is `succeeded`
    (its `result` says whether it was applied and why) or `failed`.
    """
    body.to_strategy()  # the core's rules fail now, not in the worker
    if body.profile is not None:
        cost_profile(body.profile)
    job = await jobs.submit(owner.owner_id, CONVICTION, body.model_dump(mode="json"))
    response.headers["Location"] = str(request.url_for("read_job", job_id=job.id))
    _poll_hint(response, job.status)
    return conviction_job_out(job)


@router.post(
    "/laboratory",
    summary="Search for strategies in the background",
    status_code=202,
    response_model=LaboratoryJobOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def submit_laboratory(
    body: LaboratoryIn, request: Request, response: Response, owner: OwnerDep, jobs: JobsDep
) -> LaboratoryJobOut:
    """Queue a search of the Laboratory and the gate of its best strategies (ADR-0060).

    A genetic search over the strategy grammar, ranked by an out-of-sample fitness net of the
    market's costs, on all but the last fifth of the bars; the robustness verdict of its best
    candidates with the search's trials as its *N*; and the last fifth, never seen by either,
    to tell a validated strategy from a candidate. From hundreds (`fast`) to thousands of
    backtests. Read its `Location` until `status` is `succeeded` or `failed`.
    """
    if body.profile is not None:
        cost_profile(body.profile)
    job = await jobs.submit(owner.owner_id, LABORATORY, body.model_dump(mode="json"))
    response.headers["Location"] = str(request.url_for("read_job", job_id=job.id))
    _poll_hint(response, job.status)
    return laboratory_job_out(job)


@router.post(
    "/directions",
    summary="Train the direction model in the background",
    status_code=202,
    response_model=DirectionJobOut,
    responses=problems(422, s503=NO_DATABASE),
)
async def submit_direction(
    body: DirectionIn, request: Request, response: Response, owner: OwnerDep, jobs: JobsDep
) -> DirectionJobOut:
    """Queue the direction model on a symbol: will the close be higher in `horizon` bars?

    An ensemble trained on expanding windows and judged on the stretches after each, against
    the majority class and persistence, with its conformal sets and what drove its call on
    the last bar (ADR-0069). Read its `Location` until `status` is `succeeded` (its `result`
    is the call and what the model is worth, or why there is no model) or `failed`.
    """
    job = await jobs.submit(owner.owner_id, DIRECTION, body.model_dump(mode="json"))
    response.headers["Location"] = str(request.url_for("read_job", job_id=job.id))
    _poll_hint(response, job.status)
    return direction_job_out(job)


@router.post(
    "/incubation",
    summary="Judge a strategy that incubates in the background",
    status_code=202,
    response_model=IncubationJobOut,
    responses=problems(422, s404="The owner has no such incubation.", s503=NO_DATABASE),
)
async def submit_incubation(  # noqa: PLR0917 - FastAPI injects them by name
    body: IncubationJobIn,
    request: Request,
    response: Response,
    owner: OwnerDep,
    jobs: JobsDep,
    store: IncubationsDep,
) -> IncubationJobOut:
    """Queue the verdict of a strategy fixed earlier: has it earned real money? (ADR-0074).

    Its forward record is the backtest of the strategy as it was fixed, from the first bar
    that opened after `fixed_at`, with its costs; then the gate: least days and trades, no
    decay on the way and a probabilistic Sharpe ratio of its daily equity at least the
    policy's, with what is still missing for each. The incubation is read now, under its
    owner, and the job keeps it as it was fixed. Read its `Location` until `status` is
    `succeeded` or `failed`.
    """
    stored = await use_cases.incubation(store, owner.owner_id, body.incubation_id)
    job = await jobs.submit(owner.owner_id, INCUBATION, incubation_job_parameters(stored))
    response.headers["Location"] = str(request.url_for("read_job", job_id=job.id))
    _poll_hint(response, job.status)
    return incubation_job_out(job)


@router.post(
    "/portfolio-incubation",
    summary="Judge a portfolio that incubates in the background",
    status_code=202,
    response_model=PortfolioIncubationJobOut,
    responses=problems(422, s404="The owner has no such portfolio incubation.", s503=NO_DATABASE),
)
async def submit_portfolio_incubation(  # noqa: PLR0917 - FastAPI injects them by name
    body: PortfolioIncubationJobIn,
    request: Request,
    response: Response,
    owner: OwnerDep,
    jobs: JobsDep,
    store: PortfolioIncubationsDep,
) -> PortfolioIncubationJobOut:
    """Queue the verdict of a portfolio fixed earlier: has it earned real money? (ADR-0090).

    Each member trades its share alone, as it was fixed, from the first bar of its market
    that opened after `fixed_at`, with its costs; the portfolio is their joint value on the
    sessions every market shared, and it faces the same gate as a strategy. What each member
    did alone comes with it. The portfolio is read now, under its owner, and the job keeps it
    as it was fixed, with how many portfolios the owner has fixed: it is judged among them,
    and the PSR it must reach rises with them (ADR-0092). Read its `Location` until `status`
    is `succeeded` or `failed`.
    """
    stored = await use_cases.portfolio_incubation(store, owner.owner_id, body.portfolio_id)
    family = await use_cases.portfolio_family(store, owner.owner_id)
    parameters = portfolio_incubation_job_parameters(stored, family)
    job = await jobs.submit(owner.owner_id, PORTFOLIO_INCUBATION, parameters)
    response.headers["Location"] = str(request.url_for("read_job", job_id=job.id))
    _poll_hint(response, job.status)
    return portfolio_incubation_job_out(job)


@router.get(
    "",
    summary="List jobs",
    response_model=JobPage,
    responses=problems(422, s503=NO_DATABASE),
)
async def list_jobs(
    owner: OwnerDep,
    jobs: JobsDep,
    limit: Annotated[int, Query(ge=1, le=200, description="Most jobs in a page.")] = 50,
    cursor: Annotated[str | None, Query(description="`next_cursor` of the page before.")] = None,
) -> JobPage:
    """The owner's jobs, most recently submitted first, without parameters or results."""
    return job_page(await jobs.list(owner.owner_id, limit=limit, cursor=cursor))


@router.get(
    "/{job_id}",
    name="read_job",
    summary="Read a job",
    response_model=JobDetailOut,
    responses=problems(422, s404=NOT_FOUND, s503=NO_DATABASE),
)
async def read_job(job_id: UUID, response: Response, owner: OwnerDep, jobs: JobsDep) -> JobDetail:
    """Where the job is; its result once it succeeded. `Retry-After` while it runs."""
    job = await jobs.get(owner.owner_id, job_id)
    _poll_hint(response, job.status)
    return job_detail_out(job)


@router.post(
    "/{job_id}/cancel",
    summary="Cancel a job",
    response_model=JobDetailOut,
    responses=problems(
        422,
        s404=NOT_FOUND,
        s409="The job has already finished.",
        s503=NO_DATABASE,
    ),
)
async def cancel_job(job_id: UUID, response: Response, owner: OwnerDep, jobs: JobsDep) -> JobDetail:
    """Stop a job: a queued one at once, a running one at its next progress report.

    A running job answers with `cancel_requested: true` and `status: running`; read it
    until `status` is `cancelled`.
    """
    job = await jobs.cancel(owner.owner_id, job_id)
    _poll_hint(response, job.status)
    return job_detail_out(job)


@router.delete(
    "/{job_id}",
    summary="Delete a finished job",
    status_code=204,
    responses=problems(
        422,
        s404=NOT_FOUND,
        s409="The job has not finished: cancel it first.",
        s503=NO_DATABASE,
    ),
)
async def delete_job(job_id: UUID, owner: OwnerDep, jobs: JobsDep) -> None:
    """Delete a job that has finished, with its result."""
    await jobs.remove(owner.owner_id, job_id)
