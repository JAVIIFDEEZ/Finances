"""The kinds of job the workers run, each with the handler that runs it.

A kind's parameters are the request body of its endpoint, stored as JSON when it is
submitted, and its result is the same document the synchronous endpoint would answer. A
new kind is one handler here and one endpoint in ``routers/jobs.py``.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final

from investinglab.domain.laboratory import LABORATORY_PRESETS
from investinglab.domain.retests import NEIGHBOURS, OFFSETS, Retest
from investinglab_api import use_cases
from investinglab_api.mappers import (
    backtest_out,
    conviction_out,
    direction_out,
    incubation_verdict_out,
    laboratory_out,
    parameter_space_out,
    portfolio_incubation_verdict_out,
    retests_out,
    robustness_out,
    simulation_out,
)
from investinglab_api.schemas.analysis import SimulationIn
from investinglab_api.schemas.backtest import BacktestIn
from investinglab_api.schemas.conviction import ConvictionIn
from investinglab_api.schemas.direction import DirectionIn
from investinglab_api.schemas.incubation import IncubationJobParameters
from investinglab_api.schemas.laboratory import LaboratoryIn
from investinglab_api.schemas.parameter_space import ParameterSpaceIn
from investinglab_api.schemas.portfolio_incubation import PortfolioIncubationJobParameters
from investinglab_api.schemas.retests import RetestsIn
from investinglab_api.schemas.robustness import RobustnessIn

if TYPE_CHECKING:
    from collections.abc import Mapping

    from investinglab.analytics.search import Generation
    from investinglab.ports import JsonValue
    from investinglab_api.jobs.runner import Handler, JobContext

__all__ = [
    "BACKTEST",
    "CONVICTION",
    "DIRECTION",
    "HANDLERS",
    "INCUBATION",
    "LABORATORY",
    "PARAMETER_SPACE",
    "PORTFOLIO_INCUBATION",
    "RETESTS",
    "ROBUSTNESS",
    "SIMULATION",
    "Stage",
    "backtest",
    "conviction",
    "direction",
    "incubation",
    "laboratory",
    "parameter_space",
    "portfolio_incubation",
    "retests",
    "robustness",
    "simulation",
]

SIMULATION: Final = "simulation"
"""A Monte Carlo simulation of a portfolio, larger than a request allows."""

BACKTEST: Final = "backtest"
"""A strategy on one symbol with the costs of its market (ADR-0051)."""

ROBUSTNESS: Final = "robustness"
"""Every robustness control of a strategy and its verdict: hundreds of backtests (ADR-0055)."""

RETESTS: Final = "retests"
"""The retest cascade of a strategy: what its result depends on, in about thirty backtests
(ADR-0063)."""

PARAMETER_SPACE: Final = "parameter_space"
"""A strategy's whole parameter space, backtested: SPP, up to hundreds of backtests
(ADR-0064)."""

CONVICTION: Final = "conviction"
"""A strategy sized by its meta-model's conviction: a forest trained and judged, then two
backtests out of sample (ADR-0066)."""

DIRECTION: Final = "direction"
"""The direction model: an ensemble trained on expanding windows and judged out of sample
(ADR-0069)."""
LABORATORY: Final = "laboratory"
"""A search for strategies and the gate of its best: thousands of backtests (ADR-0060)."""

INCUBATION: Final = "incubation"
"""The verdict of a strategy that incubates: its backtest since it was fixed, and the gate
(ADR-0074, ADR-0075)."""

PORTFOLIO_INCUBATION: Final = "portfolio_incubation"
"""The verdict of a portfolio that incubates: each member's backtest since it was fixed, their
joint value on the sessions they shared, and the gate (ADR-0090)."""


class Stage:
    """Stages a job reports (slugs the web translates)."""

    LOADING: Final = "loading"
    SIMULATING: Final = "simulating"
    BACKTESTING: Final = "backtesting"
    SEARCHING: Final = "searching"
    TESTING: Final = "testing"
    MODELLING: Final = "modelling"
    SUMMARISING: Final = "summarising"


async def simulation(context: JobContext) -> JsonValue:
    """Load the portfolio's history, simulate it chunk by chunk and summarise the paths."""
    request = SimulationIn.model_validate(context.parameters)
    context.progress.update(0.0, Stage.LOADING)
    portfolio = await use_cases.build_portfolio(context.toolkit, request.portfolio)
    context.progress.update(0.0, Stage.SIMULATING)

    def report(done: float) -> None:
        context.progress.update(done, Stage.SIMULATING)

    result = await asyncio.to_thread(portfolio.monte_carlo, request.to_config(), progress=report)
    context.progress.update(1.0, Stage.SUMMARISING)
    summary = await asyncio.to_thread(simulation_out, result)
    document: JsonValue = summary.model_dump(mode="json")
    return document


async def backtest(context: JobContext) -> JsonValue:
    """Download the bars (and a perpetual's funding), trade the strategy and summarise it."""
    request = BacktestIn.model_validate(context.parameters)
    context.progress.update(0.0, Stage.BACKTESTING)
    result = await use_cases.backtest(context.toolkit, request)
    context.progress.update(1.0, Stage.SUMMARISING)
    summary = await asyncio.to_thread(backtest_out, result)
    document: JsonValue = summary.model_dump(mode="json")
    return document


async def robustness(context: JobContext) -> JsonValue:
    """Download the bars, run every robustness control of the strategy and summarise them."""
    request = RobustnessIn.model_validate(context.parameters)
    context.progress.update(0.0, Stage.TESTING)
    found = await use_cases.robustness(context.toolkit, request)
    context.progress.update(1.0, Stage.SUMMARISING)
    summary = await asyncio.to_thread(robustness_out, found, request.preset)
    document: JsonValue = summary.model_dump(mode="json")
    return document


async def retests(context: JobContext) -> JsonValue:
    """Download the bars, run the strategy's retest cascade and summarise it.

    The progress counts the backtests: the strategy's own, then each history with noise,
    each later start and each neighbour, as each retest starts.
    """
    request = RetestsIn.model_validate(context.parameters)
    noise, starts = 1 + request.noise_runs, 1 + request.noise_runs + len(OFFSETS)
    backtests = starts + NEIGHBOURS
    before = {Retest.NOISE: 1, Retest.STARTING_BAR: noise, Retest.PARAMETER_SENSITIVITY: starts}
    context.progress.update(0.0, Stage.TESTING)

    def report(retest: Retest) -> None:
        context.progress.update(before.get(retest, 0) / backtests, Stage.TESTING)

    found = await use_cases.retests(context.toolkit, request, on_retest=report)
    context.progress.update(1.0, Stage.SUMMARISING)
    summary = await asyncio.to_thread(retests_out, found)
    document: JsonValue = summary.model_dump(mode="json")
    return document


async def parameter_space(context: JobContext) -> JsonValue:
    """Download the bars, backtest the strategy's parameter space and summarise it.

    The progress is the share of the combinations backtested.
    """
    request = ParameterSpaceIn.model_validate(context.parameters)
    context.progress.update(0.0, Stage.BACKTESTING)

    def report(done: float) -> None:
        context.progress.update(done, Stage.BACKTESTING)

    found = await use_cases.parameter_space(context.toolkit, request, progress=report)
    context.progress.update(1.0, Stage.SUMMARISING)
    summary = await asyncio.to_thread(parameter_space_out, found, request.to_strategy())
    document: JsonValue = summary.model_dump(mode="json")
    return document


async def conviction(context: JobContext) -> JsonValue:
    """Download the bars, label the signals, train and judge the meta-model, size and compare.

    The overlay reports no progress of its own: it is one stage, then the summary.
    """
    request = ConvictionIn.model_validate(context.parameters)
    context.progress.update(0.0, Stage.MODELLING)
    found = await use_cases.conviction(context.toolkit, request)
    context.progress.update(1.0, Stage.SUMMARISING)
    config = use_cases.conviction_config(request)
    summary = await asyncio.to_thread(conviction_out, found, config)
    document: JsonValue = summary.model_dump(mode="json")
    return document


async def direction(context: JobContext) -> JsonValue:
    """Download the bars, train and judge the direction model, keep its call and summarise it.

    A call on the latest bar goes into the owner's record, which queues its resolution.
    """
    request = DirectionIn.model_validate(context.parameters)
    context.progress.update(0.0, Stage.MODELLING)
    found = await use_cases.direction(context.toolkit, request)
    kept = await use_cases.keep_call(context.predictions, context.owner, found)
    context.progress.update(1.0, Stage.SUMMARISING)
    summary = await asyncio.to_thread(direction_out, found, kept)
    document: JsonValue = summary.model_dump(mode="json")
    return document


async def incubation(context: JobContext) -> JsonValue:
    """Download the bars since the strategy was fixed, trade it forward and judge it.

    The incubation is the one read when the job was submitted, as it was fixed: the client
    only names it. It is judged on the bars up to the moment the worker starts.
    """
    parameters = IncubationJobParameters.model_validate(context.parameters)
    judged_at = datetime.now(UTC)
    context.progress.update(0.0, Stage.BACKTESTING)
    found = await use_cases.incubation_verdict(context.toolkit, parameters.incubation, judged_at)
    context.progress.update(1.0, Stage.SUMMARISING)
    summary = incubation_verdict_out(parameters.incubation, found, judged_at)
    document: JsonValue = summary.model_dump(mode="json")
    return document


async def portfolio_incubation(context: JobContext) -> JsonValue:
    """Download each member's bars since the portfolio was fixed, trade them and judge it.

    The portfolio is the one read when the job was submitted, as it was fixed: the client
    only names it. It is judged on the bars up to the moment the worker starts, among the
    portfolios its owner had fixed when the job was submitted (ADR-0092).
    """
    parameters = PortfolioIncubationJobParameters.model_validate(context.parameters)
    judged_at = datetime.now(UTC)
    context.progress.update(0.0, Stage.BACKTESTING)
    found = await use_cases.portfolio_incubation_verdict(
        context.toolkit, parameters.portfolio, judged_at, parameters.family
    )
    context.progress.update(1.0, Stage.SUMMARISING)
    summary = await asyncio.to_thread(
        portfolio_incubation_verdict_out, parameters.portfolio, found, judged_at
    )
    document: JsonValue = summary.model_dump(mode="json")
    return document


SEARCH_SHARE: Final = 0.7
"""The share of a Laboratory's progress its search takes (the gate, the rest)."""


async def laboratory(context: JobContext) -> JsonValue:
    """Download the bars, search them for strategies and put the best through the gate.

    The progress follows the generations of each round; after the last one the gate tests
    the candidates, which it does not report one by one. The gate counts the owner's earlier
    searches of the market, and the search is recorded for the next ones (ADR-0076).
    """
    request = LaboratoryIn.model_validate(context.parameters)
    config = LABORATORY_PRESETS[request.preset]
    rounds, generations = config.restarts, config.search.generations
    context.progress.update(0.0, Stage.LOADING)

    def report(round_: int, generation: Generation) -> None:
        done = (round_ + (generation.index + 1) / generations) / rounds
        context.progress.update(SEARCH_SHARE * min(done, 1.0), Stage.SEARCHING)

    found = await use_cases.laboratory(
        context.toolkit,
        request,
        on_generation=report,
        searches=context.searches,
        owner=context.owner,
    )
    context.progress.update(1.0, Stage.SUMMARISING)
    summary = await asyncio.to_thread(laboratory_out, found, request.preset)
    document: JsonValue = summary.model_dump(mode="json")
    return document


HANDLERS: Final[Mapping[str, Handler]] = {
    SIMULATION: simulation,
    BACKTEST: backtest,
    ROBUSTNESS: robustness,
    RETESTS: retests,
    PARAMETER_SPACE: parameter_space,
    CONVICTION: conviction,
    DIRECTION: direction,
    LABORATORY: laboratory,
    INCUBATION: incubation,
    PORTFOLIO_INCUBATION: portfolio_incubation,
}
"""Every kind a worker knows how to run."""
